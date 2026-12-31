"""Pruebas unitarias rápidas y deterministas (sin GPU, red ni API keys)."""

import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))


def _asegurar_stubs_ml() -> None:
    """Permite importar lógica pura aunque no estén instalados torch/chromadb en CI."""
    if "chromadb" not in sys.modules:
        try:
            import chromadb  # noqa: F401
        except ImportError:
            sys.modules["chromadb"] = types.ModuleType("chromadb")

    if "sentence_transformers" not in sys.modules:
        try:
            import sentence_transformers  # noqa: F401
        except ImportError:
            st = types.ModuleType("sentence_transformers")
            st.SentenceTransformer = object
            sys.modules["sentence_transformers"] = st


_asegurar_stubs_ml()

from ablacion_recuperacion import BM25, fusion_rrf

from evaluar import calcular_metricas, codigo
from fidelidad import frases
from index import PATRON_CATEGORIA
from ingest import trocear


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("¿Qué cubre A01:2025?", "A01"),
        ("Diferencia entre A10 y A02", "A10"),
        ("Categoría A00 inválida", None),
        ("Categoría A11 inválida", None),
        ("Sin código de categoría", None),
    ],
)
def test_patron_categoria(texto: str, esperado: str | None) -> None:
    m = PATRON_CATEGORIA.search(texto)
    assert (m.group(0) if m else None) == esperado


def test_codigo_extrae_categoria() -> None:
    assert codigo("A01:2025 Broken Access Control") == "A01"
    assert codigo("A10_2025-Mishandling") == "A10"
    assert codigo("sin categoria") is None


def test_trocear_con_solape() -> None:
    palabras = [f"p{i}" for i in range(10)]
    trozos = trocear(" ".join(palabras), palabras=5, solape=2)
    assert trozos == [
        "p0 p1 p2 p3 p4",
        "p3 p4 p5 p6 p7",
        "p6 p7 p8 p9",
    ]


def test_trocear_texto_corto_y_vacio() -> None:
    assert trocear("una dos tres", palabras=10, solape=2) == ["una dos tres"]
    assert trocear("", palabras=10, solape=2) == []


def test_frases_filtra_oraciones_cortas() -> None:
    texto = "Sí. Esta es una oración suficientemente larga. Ok!"
    assert frases(texto) == ["Esta es una oración suficientemente larga."]


def test_calcular_metricas_acierto_y_rr() -> None:
    resultados = [
        {"fuente": "A02:2025 Security Misconfiguration", "fuente_seccion": "Descripción"},
        {"fuente": "A01:2025 Broken Access Control", "fuente_seccion": "Cómo prevenir"},
    ]
    m = calcular_metricas(resultados, "A01", "Cómo prevenir")
    assert m["hit_cat"] is True
    assert m["hit_estricta"] is True
    assert m["hit_flexible"] is True
    assert m["rr_cat"] == pytest.approx(0.5)


def test_calcular_metricas_flexible_sin_estricta() -> None:
    resultados = [
        {"fuente": "A01:2025 Broken Access Control", "fuente_seccion": "Descripción"},
    ]
    m = calcular_metricas(resultados, "A01", "Cómo prevenir")
    assert m["hit_cat"] is True
    assert m["hit_estricta"] is False
    assert m["hit_flexible"] is True
    assert m["rr_cat"] == pytest.approx(1.0)


def test_bm25_y_fusion_rrf() -> None:
    chunks = [
        {"chunk_id": "c1", "fuente": "A01:2025", "fuente_seccion": "Descripción", "texto": "broken access control permissions"},
        {"chunk_id": "c2", "fuente": "A05:2025", "fuente_seccion": "Descripción", "texto": "sql injection query database"},
        {"chunk_id": "c3", "fuente": "A02:2025", "fuente_seccion": "Descripción", "texto": "default accounts configuration"},
    ]
    bm25 = BM25(chunks)
    top = bm25.buscar("sql injection database", k=2)
    assert top[0]["chunk_id"] == "c2"

    combinado = fusion_rrf([top, [chunks[1], chunks[0]]], k=2)
    assert combinado[0]["chunk_id"] == "c2"
    assert len(combinado) == 2


def test_integridad_dataset_evaluacion() -> None:
    ruta = ROOT / "eval" / "questions.jsonl"
    lineas = [l for l in ruta.read_text(encoding="utf-8").splitlines() if l.strip()]
    preguntas = [json.loads(l) for l in lineas]

    campos_requeridos = {"id", "pregunta", "respuesta_ref", "fuente", "fuente_seccion", "tipo"}
    ids = [q["id"] for q in preguntas]

    assert len(preguntas) == 25
    assert len(ids) == len(set(ids))
    for q in preguntas:
        assert campos_requeridos.issubset(q.keys())
        assert q["pregunta"].strip()
