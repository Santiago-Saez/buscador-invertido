"""Pruebas rápidas sin dependencias (stdlib). Ejecuta: python3 test_motor.py"""
import json
import tempfile
from pathlib import Path

from buscador import InvertedIndex, search
from buscador.tokenizer import stem_es, analyze_terms
from buscador.search import parse_query, evaluate


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print(f"  ok: {msg}")


def main():
    print("== stemming / tokenización ==")
    check(stem_es("casas") == stem_es("casa"), "casas y casa comparten raíz")
    check(stem_es("hablando") == stem_es("hablaron") == stem_es("hablar"), "verbos se agrupan")
    check(stem_es("nacionalidades") == stem_es("nacional"), "sufijos -idades se reducen")
    check(stem_es("rápidamente").startswith("rapid"), "adverbio -mente se reduce")
    check(analyze_terms("El GATO") == analyze_terms("gato"), "minúsculas")
    check(analyze_terms("de la y") == [], "vacías eliminadas")

    print("== índice + BM25 + booleanos + frase ==")
    with tempfile.TemporaryDirectory() as tmp:
        docs = Path(tmp) / "docs"
        docs.mkdir()
        (docs / "a.txt").write_text("El perro negro corría por el parque.", encoding="utf-8")
        (docs / "b.txt").write_text("El gato gris miraba al perro desde la casa.", encoding="utf-8")
        (docs / "c.txt").write_text("Receta de tortilla española con huevos.", encoding="utf-8")
        idx_path = Path(tmp) / "indice.json"

        idx = InvertedIndex()
        s1 = idx.index_directory(docs)
        check(s1["indexed"] == 3, f"indexa 3 docs {s1}")
        idx.save(idx_path)

        # persistencia
        idx2 = InvertedIndex.load(idx_path)
        check(idx2.num_docs == 3, "el índice sobrevive en disco")

        # incremental: sin cambios no reindexa nada
        s2 = idx2.index_directory(docs)
        check(s2["skipped"] == 3 and s2["indexed"] == 0, f"incremental omite sin cambios {s2}")

        # incremental: solo el modificado
        (docs / "b.txt").write_text("El gato gris miraba al perro. El león rugía.", encoding="utf-8")
        s3 = idx2.index_directory(docs)
        check(s3["indexed"] == 1 and s3["skipped"] == 2, f"solo reindexa el cambiado {s3}")
        check(len(evaluate(parse_query("león"), idx2)) == 1, "el doc modificado aporta 'león'")

        # AND implícito / explícito
        check(evaluate(parse_query("perro parque"), idx2) == {"a.txt"}, "AND implícito")
        check(evaluate(parse_query("perro OR tortilla"), idx2) == {"a.txt", "b.txt", "c.txt"}, "OR une")
        check(evaluate(parse_query("perro NOT parque"), idx2) == {"b.txt"}, "NOT excluye")
        check(evaluate(parse_query("perro AND NOT parque"), idx2) == {"b.txt"}, "AND NOT")
        check(evaluate(parse_query("(perro OR tortilla) AND león"), idx2) == {"b.txt"}, "paréntesis")

        # frase exacta con comillas
        check(evaluate(parse_query('"perro negro"'), idx2) == {"a.txt"}, "frase exacta")
        check(evaluate(parse_query('"negro perro"'), idx2) == set(), "orden importa en frase")

        # ranking BM25: 'perro' aparece en a y b; a es más corto -> suele puntuar más
        res = search(idx2, "perro", docs_dir=docs)
        check(len(res) == 2 and res[0]["score"] >= res[1]["score"], "BM25 ordena por score")
        check("**" in res[0]["snippet"], f"snippet resaltado: {res[0]['snippet'][:80]}")

        # borrado incremental
        (docs / "c.txt").unlink()
        s4 = idx2.index_directory(docs)
        check(s4["removed"] == 1 and idx2.num_docs == 2, f"detecta borrados {s4}")

    print("\nTodas las pruebas pasaron.")


if __name__ == "__main__":
    main()
