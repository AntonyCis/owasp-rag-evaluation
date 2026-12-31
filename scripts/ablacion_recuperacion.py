"""Ablación de estrategias de recuperación sobre eval/questions.jsonl.

Compara sin dependencias extra:
1. Denso (sin filtro de categoría)
2. Denso + filtro por categoría (producción actual)
3. BM25 léxico (Okapi BM25 en Python puro)
4. Híbrido RRF (Denso + filtro + BM25)
"""

import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

TOKEN_RE = re.compile(r"[a-zA-Z0-9áéíóúüñÁÉÍÓÚÜÑ]+")


def tokenizar(texto: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(texto)]


class BM25:
    """Implementación ligera de Okapi BM25 para comparación léxica."""

    def __init__(self, chunks: list[dict], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.docs_tokens = [tokenizar(c["texto"]) for c in chunks]
        self.longitudes = [len(toks) for toks in self.docs_tokens]
        self.avgdl = sum(self.longitudes) / len(self.longitudes) if self.longitudes else 0.0
        self.tfs = [Counter(toks) for toks in self.docs_tokens]

        df: Counter[str] = Counter()
        for tf in self.tfs:
            for termino in tf:
                df[termino] += 1

        n_docs = len(chunks)
        self.idf = {
            t: math.log((n_docs - freq + 0.5) / (freq + 0.5) + 1.0)
            for t, freq in df.items()
        }

    def buscar(self, pregunta: str, k: int = 3) -> list[dict]:
        terminos = tokenizar(pregunta)
        scores = []
        for idx, tf in enumerate(self.tfs):
            dl = self.longitudes[idx]
            score = 0.0
            for t in terminos:
                if t not in tf:
                    continue
                freq = tf[t]
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                score += self.idf.get(t, 0.0) * (freq * (self.k1 + 1.0)) / denom
            scores.append((score, idx))

        scores.sort(key=lambda par: par[0], reverse=True)
        resultados = []
        for score, idx in scores[:k]:
            c = self.chunks[idx]
            resultados.append(
                {
                    "chunk_id": c["chunk_id"],
                    "fuente": c["fuente"],
                    "fuente_seccion": c["fuente_seccion"],
                    "score_bm25": score,
                    "documento": c["texto"],
                }
            )
        return resultados


def fusion_rrf(
    listas: list[list[dict]], k: int = 3, rrf_k: int = 60
) -> list[dict]:
    """Combina rankings con Reciprocal Rank Fusion."""
    puntajes: dict[str, float] = {}
    items: dict[str, dict] = {}
    for lista in listas:
        for rango, doc in enumerate(lista, start=1):
            cid = doc["chunk_id"]
            puntajes[cid] = puntajes.get(cid, 0.0) + 1.0 / (rrf_k + rango)
            items.setdefault(cid, doc)

    ordenados = sorted(puntajes.items(), key=lambda par: par[1], reverse=True)
    return [items[cid] for cid, _ in ordenados[:k]]


def evaluar_estrategia(nombre: str, preguntas: list[dict], fn, k: int = 3) -> dict:
    from evaluar import calcular_metricas, codigo

    hits_cat = hits_est = hits_flex = 0
    suma_rr = 0.0
    for q in preguntas:
        resultados = fn(q["pregunta"])
        m = calcular_metricas(resultados, codigo(q["fuente"]), q["fuente_seccion"])
        hits_cat += m["hit_cat"]
        hits_est += m["hit_estricta"]
        hits_flex += m["hit_flexible"]
        suma_rr += m["rr_cat"]

    n = len(preguntas)
    return {
        "nombre": nombre,
        "n": n,
        "cat": hits_cat,
        "flex": hits_flex,
        "est": hits_est,
        "mrr": suma_rr / n,
    }


def main() -> None:
    from evaluar import cargar_preguntas
    from index import buscar, cargar_chunks

    k = 3
    k_pool = 10
    preguntas = cargar_preguntas()
    chunks = cargar_chunks()
    bm25 = BM25(chunks)

    estrategias = [
        ("Denso (sin filtro)", lambda p: buscar(p, k=k, usar_filtro=False)),
        ("Denso + filtro categoría", lambda p: buscar(p, k=k, usar_filtro=True)),
        ("BM25 (léxico)", lambda p: bm25.buscar(p, k=k)),
        (
            "Híbrido RRF (denso+filtro + BM25)",
            lambda p: fusion_rrf(
                [buscar(p, k=k_pool, usar_filtro=True), bm25.buscar(p, k=k_pool)],
                k=k,
            ),
        ),
    ]

    print("| Estrategia | Recall@3 cat | Recall@3 sec flex | Recall@3 sec est | MRR@3 cat |")
    print("|---|---|---|---|---|")
    for nombre, fn in estrategias:
        r = evaluar_estrategia(nombre, preguntas, fn, k=k)
        n = r["n"]
        print(
            f"| {r['nombre']} "
            f"| {r['cat']}/{n} ({r['cat'] / n:.0%}) "
            f"| {r['flex']}/{n} ({r['flex'] / n:.0%}) "
            f"| {r['est']}/{n} ({r['est'] / n:.0%}) "
            f"| {r['mrr']:.3f} |"
        )


if __name__ == "__main__":
    main()
