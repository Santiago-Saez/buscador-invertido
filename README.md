# Motor de búsqueda de texto completo (español)

Búsqueda sobre un directorio de documentos (`.txt` / `.md`) con índice invertido,
ranking BM25, frases exactas y operadores booleanos. Sin dependencias: solo la
biblioteca estándar de Python 3.10+.

```
docs_ejemplo/ ──index──▶ indice.json ──search──▶ resultados con **resaltado**
```

## Uso rápido

```bash
cd buscador-invertido
python3 -m buscador index docs_ejemplo --index indice.json
python3 -m buscador search 'perro AND "perro negro" NOT gato' --docs docs_ejemplo
python3 -m buscador search 'tortilla OR museos' --docs docs_ejemplo
python3 -m buscador stats --index indice.json
python3 test_motor.py   # pruebas (sin dependencias)
```

Sintaxis de consulta:

| Sintaxis | Ejemplo | Significado |
|---|---|---|
| palabra | `gato` | documentos que la contienen (tras stemming) |
| `"frase"` | `"perro negro"` | palabras adyacentes, en ese orden |
| `AND` (o espacio) | `perro parque` | intersección |
| `OR` | `perro OR gato` | unión |
| `NOT` / `-` | `perro NOT parque`, `perro -parque` | exclusión |
| `( )` | `(perro OR gato) AND casa` | agrupación |

Los resultados salen ordenados por BM25 e incluyen un fragmento de contexto con
la coincidencia entre `**`, p. ej. `El **perro** **negro** corría…`.

## Cómo funciona

1. **Análisis** (`buscador/tokenizer.py`): minúsculas → quita tildes (conserva
   `ñ`) → elimina ~150 palabras vacías → stemming por reglas (quita sufijos
   derivacionales como `-mente`/`-ción`, terminaciones verbales como
   `-ando`/`-aron` y plurales). Así `casas`, `rápidamente` o `hablando` caen en
   la misma raíz que `casa`, `rápido` o `hablar`.
2. **Índice invertido con posiciones** (`buscador/index.py`): `término → {doc:
   [posiciones]}` más metadatos por documento (ruta, `mtime`, tamaño,
   longitud). Se guarda como JSON con escritura atómica (`*.tmp` + `os.replace`).
3. **Incremental**: `index_directory()` compara `(mtime, tamaño)` de cada
   archivo con lo guardado; solo relee los nuevos o modificados y da de baja
   los borrados. Reindexar sin cambios es casi gratis.
4. **Búsqueda** (`buscador/search.py`): descenso recursivo (`NOT > AND > OR`,
   `AND` implícito) → filtrado booleano por conjuntos → orden BM25 → snippet
   con la ventana de ~22 palabras con más aciertos, resaltada con `**`.

## BM25 con mis propias palabras

Imagina que cada palabra de tu consulta vota por los documentos que la
contienen, pero no todos los votos valen lo mismo. BM25 suma, palabra por
palabra, un puntaje con tres intuiciones:

**1. Rareza (IDF): acertar una palabra rara vale más que acertar una común.**
Si buscas `tortilla`, un documento que la contiene dice mucho; si buscas algo
que sale en casi todos los documentos, dice poco. Por eso cada término se
multiplica por `IDF = log(1 + (N − n + 0.5) / (n + 0.5))`, donde `N` es el total
de documentos y `n` cuántos contienen el término. El `+0.5` es un suavizado
para no dividir por cero, y el `+1` dentro del logaritmo (truco popularizado
por Lucene) evita puntajes negativos cuando la palabra aparece en más de la
mitad del corpus.

**2. Frecuencia con rendimientos decrecientes: repetir ayuda, pero cada
repetición extra ayuda menos.** Que `perro` salga 2 veces en vez de 1 es una
señal fuerte; que salga 20 veces en vez de 19, casi irrelevante (podría ser
relleno). Esto se modela con `tf·(k1+1) / (tf + k1·norma)`: crece con `tf`
pero se aplana hacia un techo de `k1+1`. Con el clásico `k1 = 1.5`, la curva
se satura rápido: las primeras menciones mandan.

**3. Normalización por longitud: un documento largo no debería ganar solo por
tener más palabras.** Un texto de 2000 palabras contiene casi todo por
casualidad. Por eso el denominador incluye `norma = 1 − b + b·(|D| / media)`,
donde `|D|` es la longitud del documento y `media` la longitud media del
corpus. Con `b = 0.75` penalizamos 3/4 por desviación de longitud y dejamos
1/4 sin penalizar, el equilibrio que mejor funcionó en los experimentos
clásicos de Okapi.

Juntando las tres ideas, la fórmula implementada en `score_doc()` es:

```
score(D, Q) = Σ  IDF(t) · [ tf(t,D)·(k1+1) / (tf(t,D) + k1·(1 − b + b·|D|/media)) ]
              t ∈ Q
```

En este motor cada término positivo del booleano suma su BM25; una frase
exacta `"perro negro"` además suma el BM25 de cada palabra más un bonus
`pf/(pf+1)` por cada aparición exacta de la frase (posiciones consecutivas),
así lo literal ordena por encima de lo disperso. Los términos bajo `NOT` solo
filtran, no puntúan.

## Límites conocidos

- El stemmer es por reglas, no un Snowball completo: agrupa bien familias
  comunes pero puede unir de más (sobre-stemming) en palabras cortas.
- Las posiciones ignoran las stopwords, así que `"casa de campo"` casa con
  `casa campo` adyacentes. Simplificación habitual a cambio de mejor recall.
- El índice es un único JSON: perfecto hasta decenas de miles de documentos;
  para millones convendría un formato por segmentos (o SQLite).

## Estructura

```
buscador-invertido/
├── buscador/
│   ├── tokenizer.py   # normalización + stopwords + stemming ES
│   ├── index.py       # índice invertido, JSON en disco, incremental
│   ├── search.py      # parser, BM25, frases, snippets
│   └── cli.py         # `index / search / stats`
├── docs_ejemplo/      # 4 documentos de muestra
├── test_motor.py      # pruebas con stdlib
└── README.md
```
