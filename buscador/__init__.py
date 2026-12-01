"""Motor de búsqueda de texto completo (español)."""
from .tokenizer import analyze, stem_es, STOPWORDS
from .index import InvertedIndex, index_directory
from .search import search, parse_query

__all__ = ["analyze", "stem_es", "STOPWORDS", "InvertedIndex", "index_directory", "search", "parse_query"]
__version__ = "1.0.0"
