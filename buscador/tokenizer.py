"""Tokenización + normalización + stopwords + stemming para español.

Solo usa la biblioteca estándar para no tener dependencias.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_WORD_RE = re.compile(r"[a-záéíóúüñ0-9]+", re.IGNORECASE)

# Lista compacta pero efectiva de vacías en español (~150).
STOPWORDS = frozenset("""
de la el en y a los del se las por un para con no una su al lo como mas pero sus
le ya o porque esta entre cuando muy sin sobre tambien me hasta hay donde quien
desde todo nos durante todos uno les ni contra otros ese eso ante ellos e esto
mi antes algunos que unos yo otro otras otra tanto esa estos mucho quienes nada
muchos cual poco ella estar estas algo mis tu tus ellas nosotros nuestro nuestros
nuestra nuestras vosotros vuestro vuestros vuestra vuestras os mio mia mios mias
tuyo tuya tuyos tuyas suyo suya suyos suyas este esta estos estas aquel aquella
aquellos aquellas cual cuales cuanto cuanta cuantos cuantas todo toda todos todas
sea sean ser fue fueron ha han hay sido son es son era eran este estoy estas estan
muy fue sin fin tan cada cual cualesquiera demas demas igual incluso aunque hacia
tras cual
""".split())

_ACCENT_MAP = str.maketrans({
    "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u",
    "Á": "a", "É": "e", "Í": "i", "Ó": "o", "Ú": "u", "Ü": "u",
})


def strip_accents(word: str) -> str:
    """Quita tildes (conserva la ñ) para que 'rápido' y 'rapido' coincidan."""
    return word.translate(_ACCENT_MAP)


# Sufijos ordenados de largo a corto dentro de cada grupo.
# No pretende ser un Snowball perfecto: es un stemmer por reglas
# que agrupa familias (casa/casas, hablar/hablando/hablaron, rápido/rápidamente).
_DERIVATIONAL = [
    "adamente", "iblemente", "emente",
    "amiento", "imiento", "amientos", "imientos",
    "aciones", "ación", "adoras", "adores", "adora", "ador",
    "ancias", "ancia", "encias", "encia",
    "logias", "logia",
    "idades", "idad",
    "ivas", "ivos", "iva", "ivo",
    "mente", "amente",
    "ismos", "ismo", "ables", "able", "ibles", "ible",
    "istas", "ista", "osos", "oso", "osas", "osa",
    "icos", "ico", "icas", "ica",
]

_VERBAL = [
    "ando", "iendo",
    "aron", "aran", "asen", "asen", "aban", "abais", "arian", "ieran", "iesen",
    "asteis", "aste", "iste", "isteis", "amos", "emos", "imos",
    "ados", "idos", "adas", "idas", "ado", "ido", "ada", "ida",
    "aba", "ara", "iera", "iese", "ia", "an", "en",
    "ar", "er", "ir",
]

_NOMINAL = ["es", "s", "as", "os", "a", "o", "e"]


def stem_es(word: str) -> str:
    """Stemming por reglas para español.

    1. Quita el sufijo derivacional más largo posible (nacionalidades -> nacional).
    2. Quita la terminación verbal (hablando -> habl).
    3. Quita el plural/género residual (casas -> cas).
    Cada paso exige dejar una raíz de al menos 3 letras para no destrozar
    palabras cortas como 'mar' o 'pie'.
    """
    w = strip_accents(word.lower())
    if len(w) <= 3:
        return w

    def _strip(group: list[str], min_root: int = 3) -> bool:
        nonlocal w
        for suf in group:
            if w.endswith(suf) and len(w) - len(suf) >= min_root:
                w = w[: -len(suf)]
                return True
        return False

    # Derivacional: una sola vez (el sufijo más largo manda).
    _strip(sorted(_DERIVATIONAL, key=len, reverse=True))
    # Verbal: una sola vez.
    _strip(sorted(_VERBAL, key=len, reverse=True))
    # Nominal/plural: una sola vez. Umbral bajo (>3) para que
    # 'casa' (4) y 'casas' (5) colapsen en la misma raíz 'cas'.
    if len(w) > 3:
        _strip(sorted(_NOMINAL, key=len, reverse=True))
    return w


@dataclass
class Token:
    stem: str
    pos: int        # índice en el flujo original de palabras (0, 1, 2, ...)
    start: int      # offset de caracteres donde empieza
    end: int        # offset de caracteres donde termina
    surface: str    # forma original tal como aparece en el texto


def tokenize_raw(text: str) -> list[tuple[str, int, int]]:
    """Divide en palabras en minúsculas con sus offsets. Sin filtrar nada."""
    out: list[tuple[str, int, int]] = []
    for m in _WORD_RE.finditer(text.lower()):
        out.append((m.group(0), m.start(), m.end()))
    return out


def analyze(text: str) -> list[Token]:
    """Pipeline completo: tokenizar -> quitar vacías -> stemming.

    La posición `pos` es secuencial sobre tokens conservados (sin vacías)."""
    tokens: list[Token] = []
    kept = 0
    for i, (surface, s, e) in enumerate(tokenize_raw(text)):
        folded = strip_accents(surface)
        if folded in STOPWORDS:
            continue
        tokens.append(Token(stem=stem_es(surface), pos=kept, start=s, end=e, surface=surface))
        kept += 1
    return tokens


def analyze_terms(text: str) -> list[str]:
    """Versión ligera para consultas: devuelve solo los stems."""
    return [t.stem for t in analyze(text)]
