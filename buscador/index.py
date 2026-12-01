"""Índice invertido con posiciones, persistido en disco e incremental."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .tokenizer import analyze

TEXT_EXTS = {".txt", ".md", ".markdown", ".rst"}


class InvertedIndex:
    """postings: término -> {doc_id: [posiciones]}. docs: doc_id -> metadatos."""

    def __init__(self) -> None:
        self.postings: dict[str, dict[str, list[int]]] = {}
        self.docs: dict[str, dict] = {}

    # -- mutación ---------------------------------------------------------
    def add_document(self, doc_id: str, text: str, path: str = "", mtime: float = 0.0, size: int = 0) -> None:
        self.remove_document(doc_id)  # reindexación idempotente
        tokens = analyze(text)
        for tok in tokens:
            post = self.postings.setdefault(tok.stem, {})
            post.setdefault(doc_id, []).append(tok.pos)
        self.docs[doc_id] = {
            "path": path or doc_id,
            "mtime": mtime,
            "size": size,
            "length": len(tokens),  # nº de tokens indexados (sin vacías)
        }

    def remove_document(self, doc_id: str) -> None:
        if doc_id not in self.docs:
            return
        del self.docs[doc_id]
        empty: list[str] = []
        for term, post in self.postings.items():
            if doc_id in post:
                del post[doc_id]
                if not post:
                    empty.append(term)
        for term in empty:
            del self.postings[term]

    # -- estadísticas ------------------------------------------------------
    @property
    def num_docs(self) -> int:
        return len(self.docs)

    def avgdl(self) -> float:
        if not self.docs:
            return 0.0
        return sum(d["length"] for d in self.docs.values()) / len(self.docs)

    def doc_freq(self, term: str) -> int:
        return len(self.postings.get(term, {}))

    # -- persistencia ------------------------------------------------------
    def to_dict(self) -> dict:
        return {"postings": self.postings, "docs": self.docs, "version": 1}

    @classmethod
    def from_dict(cls, data: dict) -> "InvertedIndex":
        idx = cls()
        idx.postings = data.get("postings", {})
        idx.docs = data.get("docs", {})
        return idx

    def save(self, index_path: str | Path) -> None:
        index_path = Path(index_path)
        index_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = index_path.with_suffix(index_path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False)
        os.replace(tmp, index_path)  # escritura atómica

    @classmethod
    def load(cls, index_path: str | Path) -> "InvertedIndex":
        with open(index_path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

    # -- indexación incremental -------------------------------------------
    def index_directory(self, docs_dir: str | Path, extensions: set[str] | None = None) -> dict:
        """Recorre docs_dir; solo (re)indexa archivos nuevos o modificados.

        Detecta cambios por (mtime, size) y elimina del índice los
        documentos cuyo archivo ya no existe. Devuelve estadísticas.
        """
        docs_dir = Path(docs_dir)
        exts = extensions or TEXT_EXTS
        stats = {"indexed": 0, "skipped": 0, "removed": 0}

        seen: set[str] = set()
        for file in sorted(docs_dir.rglob("*")):
            if not file.is_file() or file.suffix.lower() not in exts:
                continue
            doc_id = str(file.relative_to(docs_dir))
            seen.add(doc_id)
            st = file.stat()
            prev = self.docs.get(doc_id)
            if prev and prev.get("mtime") == st.st_mtime and prev.get("size") == st.st_size:
                stats["skipped"] += 1  # sin cambios: no se toca
                continue
            try:
                text = file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            self.add_document(doc_id, text, path=str(file), mtime=st.st_mtime, size=st.st_size)
            stats["indexed"] += 1

        for doc_id in [d for d in self.docs if d not in seen]:
            self.remove_document(doc_id)
            stats["removed"] += 1
        return stats


def index_directory(docs_dir: str | Path, index_path: str | Path) -> dict:
    """Helper: carga el índice existente (si lo hay), actualiza y guarda."""
    index_path = Path(index_path)
    idx = InvertedIndex.load(index_path) if index_path.exists() else InvertedIndex()
    stats = idx.index_directory(docs_dir)
    idx.save(index_path)
    return stats
