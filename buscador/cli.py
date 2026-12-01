"""CLI: indexar un directorio y buscar desde la terminal."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .index import InvertedIndex
from .search import search


def cmd_index(args: argparse.Namespace) -> None:
    idx = InvertedIndex.load(args.index) if Path(args.index).exists() else InvertedIndex()
    stats = idx.index_directory(args.docs)
    idx.save(args.index)
    print(f"Documentos en índice: {idx.num_docs} | "
          f"indexados: {stats['indexed']}, sin cambios: {stats['skipped']}, "
          f"eliminados: {stats['removed']}")
    print(f"Índice guardado en {args.index}")


def cmd_search(args: argparse.Namespace) -> None:
    idx = InvertedIndex.load(args.index)
    results = search(idx, args.query, top_k=args.top, docs_dir=args.docs)
    if not results:
        print("Sin resultados.")
        return
    for i, r in enumerate(results, 1):
        print(f"\n{i}. {r['doc_id']}  (score={r['score']})")
        print(f"   {r['snippet']}")


def cmd_stats(args: argparse.Namespace) -> None:
    idx = InvertedIndex.load(args.index)
    print(f"Documentos: {idx.num_docs}")
    print(f"Términos únicos: {len(idx.postings)}")
    print(f"Longitud media (tokens sin vacías): {idx.avgdl():.1f}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="buscador",
                                description="Búsqueda de texto completo en español (BM25).")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("index", help="Indexar (incrementalmente) un directorio.")
    pi.add_argument("docs", help="Directorio con .txt/.md")
    pi.add_argument("--index", default="indice.json", help="Ruta del índice persistido.")
    pi.set_defaults(func=cmd_index)

    ps = sub.add_parser("search", help="Buscar en el índice.")
    ps.add_argument("query", help='Consulta. Ej: \'gato AND "perro negro" NOT calle\'')
    ps.add_argument("--docs", default=None, help="Directorio de documentos (para snippets).")
    ps.add_argument("--index", default="indice.json", help="Ruta del índice persistido.")
    ps.add_argument("--top", type=int, default=10)
    ps.add_argument("--json", action="store_true", help="Salida en JSON.")
    ps.set_defaults(func=cmd_search)

    pg = sub.add_parser("stats", help="Estadísticas del índice.")
    pg.add_argument("--index", default="indice.json", help="Ruta del índice persistido.")
    pg.set_defaults(func=cmd_stats)
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    if getattr(args, "json", False) and args.cmd == "search":
        idx = InvertedIndex.load(args.index)
        print(json.dumps(search(idx, args.query, top_k=args.top, docs_dir=args.docs),
                         ensure_ascii=False, indent=2))
    else:
        args.func(args)


if __name__ == "__main__":
    main()
