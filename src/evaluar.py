import json
import re
import sys
from pathlib import Path

sys.path.insert(0, "src")
from index import buscar

PREGUNTAS = Path("eval/questions.jsonl")
SECCION_GENERAL = "Descripción"


def codigo(texto: str) -> str | None:
    """Extrae el código de categoría, por ejemplo 'A01', de cualquier formato de nombre."""
    m = re.search(r"A\d{2}", texto)
    return m.group(0) if m else None

def cargar_preguntas() -> list[dict]:
    return [
        json.loads(linea)
        for linea in PREGUNTAS.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]


def calcular_metricas(
    resultados: list[dict], cat_ref: str | None, seccion_ref: str
) -> dict:
    """Calcula aciertos de categoría/sección y rango recíproco (RR) para una pregunta."""
    misma_cat = [r for r in resultados if codigo(r["fuente"]) == cat_ref]
    hit_cat = bool(misma_cat)
    hit_estricta = any(r["fuente_seccion"] == seccion_ref for r in misma_cat)
    hit_flexible = any(
        r["fuente_seccion"] in (seccion_ref, SECCION_GENERAL) for r in misma_cat
    )

    rr_cat = 0.0
    for idx, r in enumerate(resultados, start=1):
        if codigo(r["fuente"]) == cat_ref:
            rr_cat = 1.0 / idx
            break

    return {
        "hit_cat": hit_cat,
        "hit_estricta": hit_estricta,
        "hit_flexible": hit_flexible,
        "rr_cat": rr_cat,
    }


def evaluar(k: int = 3) -> None:
    preguntas = cargar_preguntas()
    hits_cat = hits_estricta = hits_flexible = 0
    suma_rr = 0.0

    for q in preguntas:
        resultados = buscar(q["pregunta"], k=k)
        cat_ref = codigo(q["fuente"])
        seccion_ref = q["fuente_seccion"]

        m = calcular_metricas(resultados, cat_ref, seccion_ref)
        hits_cat += m["hit_cat"]
        hits_estricta += m["hit_estricta"]
        hits_flexible += m["hit_flexible"]
        suma_rr += m["rr_cat"]

        primero = resultados[0]
        print(
            f"{q['id']} | cat {'OK' if m['hit_cat'] else 'NO'} "
            f"| sec estricta {'OK' if m['hit_estricta'] else 'NO'} "
            f"| sec flexible {'OK' if m['hit_flexible'] else 'NO'} "
            f"| rr {m['rr_cat']:.2f} "
            f"| top1: {codigo(primero['fuente'])} {primero['fuente_seccion']}"
        )

    n = len(preguntas)
    print(f"\nRecall@{k} categoría:        {hits_cat}/{n} ({hits_cat / n:.1%})")
    print(f"Recall@{k} sección estricta: {hits_estricta}/{n} ({hits_estricta / n:.1%})")
    print(f"Recall@{k} sección flexible: {hits_flexible}/{n} ({hits_flexible / n:.1%})")
    print(f"MRR@{k} categoría:           {suma_rr / n:.3f}")


if __name__ == "__main__":
    evaluar(k=3)