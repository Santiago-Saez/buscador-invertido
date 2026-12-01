"""Parser booleano + ranking BM25 + snippets resaltados."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from .index import InvertedIndex
from .tokenizer import analyze_terms, stem_es, strip_accents, STOPWORDS

K1 = 1.5
B = 0.75

# ------------------------------------------------------------------ AST ----
@dataclass
class Term:
    stems: list[str]   # 1 elemento = palabra; N = frase exacta
    raw: str
    is_phrase: bool


# Nodo: ("TERM", Term) | ("NOT", hijo) | ("AND"/"OR", izq, der)
Node = tuple


def _lex(query: str) -> list[str]:
    """Separa operadores, paréntesis, frases entre comillas y palabras."""
    out: list[str] = []
    i = 0
    while i < len(query):
        c = query[i]
        if c.isspace():
            i += 1
        elif c in "()":
            out.append(c)
            i += 1
        elif c == '"':
            j = query.find('"', i + 1)
            j = len(query) if j == -1 else j
            out.append(query[i:j + 1])
            i = j + 1
        else:
            m = re.match(r"[^\s()\"]+", query[i:])
            assert m
            out.append(m.group(0))
            i += len(m.group(0))
    return out


def _to_term(tok: str) -> Term:
    if tok.startswith('"'):
        inner = tok.strip('"')
        return Term(stems=analyze_terms(inner), raw=inner, is_phrase=True)
    stems = analyze_terms(tok)
    if not stems:  # p. ej. una stopword: conserva algo buscable para no romper el AND
        stems = [stem_es(strip_accents(tok.lower()))]
    return Term(stems=stems, raw=tok, is_phrase=False)


def parse_query(query: str) -> Node | None:
    """Descenso recursivo. Precedencia: NOT > AND (implícito y explícito) > OR.

    `a b` equivale a `a AND b`. `-gato` equivale a `NOT gato`.
    Devuelve None si la consulta está vacía.
    """
    toks = _lex(query)
    norm: list[str] = []
    for t in toks:
        u = t.upper()
        norm.append(u if u in ("AND", "OR", "NOT") else t)
    # `-palabra` -> `NOT palabra`
    exp: list[str] = []
    for t in norm:
        if isinstance(t, str) and t.startswith("-") and len(t) > 1 and t not in ("AND", "OR", "NOT"):
            exp += ["NOT", t[1:]]
        else:
            exp.append(t)
    toks = exp
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def next_():
        nonlocal pos
        t = toks[pos] if pos < len(toks) else None
        pos += 1
        return t

    def parse_or():
        node = parse_and()
        while peek() == "OR":
            next_()
            rhs = parse_and()
            node = ("OR", node, rhs)
        return node

    def parse_and():
        node = parse_unary()
        while True:
            p = peek()
            if p == "AND":
                next_()
                node = ("AND", node, parse_unary())
            elif p is not None and p not in ("OR", ")"):
                node = ("AND", node, parse_unary())  # AND implícito
            else:
                break
        return node

    def parse_unary():
        if peek() == "NOT":
            next_()
            return ("NOT", parse_unary())
        return parse_primary()

    def parse_primary():
        p = peek()
        if p == "(":
            next_()
            node = parse_or()
            if peek() == ")":
                next_()
            return node
        next_()
        return ("TERM", _to_term(p or ""))

    if not toks:
        return None
    return parse_or()


# --------------------------------------------------------------- matching ---
def _docs_for_term(term: Term, idx: InvertedIndex) -> set[str]:
    if not term.stems:
        return set(idx.docs.keys())  # frase hecha solo de vacías: no filtra
    if not term.is_phrase:
        return set(idx.postings.get(term.stems[0], {}).keys())
    return phrase_docs(term.stems, idx)


def phrase_docs(stems: list[str], idx: InvertedIndex) -> set[str]:
    """Documentos donde los stems aparecen en posiciones consecutivas."""
    if not stems:
        return set()
    postings = [idx.postings.get(s, {}) for s in stems]
    candidates = set(postings[0])
    for p in postings[1:]:
        candidates &= set(p)
    hits: set[str] = set()
    for doc in candidates:
        pos_lists = [p[doc] for p in postings]
        later = [set(pl) for pl in pos_lists[1:]]
        for base in pos_lists[0]:
            if all((base + k + 1) in later[k] for k in range(len(later))):
                hits.add(doc)
                break
    return hits


def phrase_freq(stems: list[str], doc: str, idx: InvertedIndex) -> int:
    postings = [idx.postings.get(s, {}).get(doc, []) for s in stems]
    if any(not pl for pl in postings):
        return 0
    later = [set(pl) for pl in postings[1:]]
    return sum(1 for b in postings[0]
               if all((b + k + 1) in later[k] for k in range(len(later))))


def evaluate(node: Node | None, idx: InvertedIndex) -> set[str]:
    """Evalúa el booleano sobre conjuntos de documentos."""
    if node is None:
        return set()
    if node[0] == "TERM":
        return _docs_for_term(node[1], idx)
    if node[0] == "NOT":
        return set(idx.docs.keys()) - evaluate(node[1], idx)
    if node[0] == "AND":
        return evaluate(node[1], idx) & evaluate(node[2], idx)
    if node[0] == "OR":
        return evaluate(node[1], idx) | evaluate(node[2], idx)
    raise ValueError(f"nodo desconocido: {node[0]}")


def positive_terms(node: Node | None) -> list[Term]:
    """Términos con polaridad positiva (nº par de NOT encima). Solo esos puntúan en BM25."""
    out: list[Term] = []

    def walk(n: Node | None, negated: bool) -> None:
        if n is None:
            return
        if n[0] == "TERM":
            if not negated:
                out.append(n[1])
        elif n[0] == "NOT":
            walk(n[1], not negated)
        else:
            walk(n[1], negated)
            walk(n[2], negated)

    walk(node, False)
    return out


# ------------------------------------------------------------------ BM25 ---
def idf(n_containing: int, n_total: int) -> float:
    # Variante siempre positiva (la de Lucene/Okapi con +1 dentro del log).
    return math.log(1 + (n_total - n_containing + 0.5) / (n_containing + 0.5))


def bm25(tf: float, df: int, doc_len: int, avgdl: float, n_total: int,
         k1: float = K1, b: float = B) -> float:
    norm = k1 * (1 - b + b * (doc_len / avgdl)) if avgdl else k1
    return idf(df, n_total) * (tf * (k1 + 1)) / (tf + norm)


def score_doc(doc: str, terms: list[Term], idx: InvertedIndex) -> float:
    N = idx.num_docs
    avg = idx.avgdl() or 1.0
    dlen = idx.docs[doc]["length"] or 1
    total = 0.0
    for t in terms:
        if t.is_phrase:
            if not t.stems:
                continue
            pf = phrase_freq(t.stems, doc, idx)
            if pf == 0:
                continue
            # La frase puntúa como la suma de sus palabras + bonus por exactitud.
            s = sum(
                bm25(len(idx.postings.get(s, {}).get(doc, [])),
                     idx.doc_freq(s), dlen, avg, N)
                for s in t.stems
            )
            total += s + 1.0 * pf / (pf + 1)
        else:
            tf = len(idx.postings.get(t.stems[0], {}).get(doc, []))
            if tf:
                total += bm25(tf, idx.doc_freq(t.stems[0]), dlen, avg, N)
    return total


# --------------------------------------------------------------- snippets ---
def make_snippet(text: str, query_stems: set[str], width: int = 160) -> str:
    """Mejor ventana de ~width caracteres con más coincidencias, con **resaltado**."""
    words = [(m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    if not words:
        return ""
    stems = []
    for surf, _, _ in words:
        core = re.sub(r"^[^a-záéíóúüñ0-9]+|[^a-záéíóúüñ0-9]+$", "", surf.lower())
        stems.append(stem_es(core) if core and strip_accents(core) not in STOPWORDS else "")
    hit_idx = [i for i, s in enumerate(stems) if s in query_stems]
    if not hit_idx:
        cut = text[:width].strip()
        return cut + ("…" if len(text) > width else "")

    # Ventana de palabras que maximiza nº de hits.
    WIN = 22
    best, best_n = 0, -1
    for start in [max(0, h - WIN // 2) for h in hit_idx]:
        n = sum(1 for h in hit_idx if start <= h < start + WIN)
        if n > best_n:
            best, best_n = start, n
    lo = words[best][1]
    hi = words[min(best + WIN, len(words)) - 1][2]
    if hi - lo > width + 40:
        hi = lo + width + 40
    start_c = max(0, lo - 20)
    frag = text[start_c:hi]
    lstrip = len(frag) - len(frag.lstrip())
    frag = frag.strip()
    prefix = "…" if start_c > 0 else ""
    suffix = "…" if hi < len(text) else ""

    spans = [(s, e) for i, (_, s, e) in enumerate(words)
             if stems[i] in query_stems and s >= start_c and e <= hi]
    for s, e in sorted(spans, reverse=True):
        a, b = s - start_c - lstrip, e - start_c - lstrip
        if 0 <= a < b <= len(frag):
            frag = frag[:a] + "**" + frag[a:b] + "**" + frag[b:]
    # Recorta a ~width caracteres visibles sin romper el resaltado a medias.
    plain_len = len(re.sub(r"\*\*", "", frag))
    if plain_len > width + 60:
        frag = frag[: width + 60].rsplit(" ", 1)[0] + "…"
        suffix = ""
    return prefix + frag + suffix


def search(idx: InvertedIndex, query: str, top_k: int = 10,
           docs_dir: str | Path | None = None) -> list[dict]:
    """Búsqueda booleana + orden BM25 + snippet. Devuelve lista de dicts."""
    node = parse_query(query)
    if node is None:
        return []
    matched = evaluate(node, idx)
    terms = positive_terms(node)
    scoring = terms or [t for t in _all_terms(node)]  # `NOT x` puro: puntúa por x igual
    query_stems = {s for t in scoring for s in t.stems}

    results: list[dict] = []
    for doc in matched:
        score = score_doc(doc, terms, idx)
        info = idx.docs[doc]
        fpath = Path(info["path"])
        if not fpath.is_absolute() and docs_dir is not None:
            fpath = Path(docs_dir) / doc
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        results.append({
            "doc_id": doc,
            "path": info["path"],
            "score": round(score, 4),
            "snippet": make_snippet(text, query_stems),
        })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:top_k]


def _all_terms(node: Node | None) -> list[Term]:
    out: list[Term] = []

    def walk(n: Node | None) -> None:
        if n is None:
            return
        if n[0] == "TERM":
            out.append(n[1])
        elif n[0] == "NOT":
            walk(n[1])
        else:
            walk(n[1])
            walk(n[2])

    walk(node)
    return out
