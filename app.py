try:
    import spaces  # Requerido antes de torch en Hugging Face Spaces
except ImportError:
    spaces = None
import os

os.environ["CUDA_VISIBLE_DEVICES"] = ""

import sys
from pathlib import Path

import chromadb
import gradio as gr
import requests

SRC_DIR = Path(__file__).resolve().parent / "src"
sys.path.insert(0, str(SRC_DIR))
from index import COLECCION, INDEX_DIR, buscar, construir_indice

PROVEEDOR = os.getenv("PROVEEDOR_LLM", "ollama").lower()

PROMPT = (
    "Responde la pregunta usando solo el contexto. "
    "Si el contexto no basta, dilo. Responde en español y de forma breve.\n\n"
    "Contexto:\n{contexto}\n\nPregunta: {pregunta}\nRespuesta:"
)

AVISO = (
    "Respuesta generada por un modelo pequeño. Verifica siempre contra los fragmentos mostrados: "
    "el sistema mide adherencia al contexto, no veracidad."
)

EJEMPLOS = [
    ["¿Qué riesgo cubre A01:2025 Broken Access Control?"],
    ["¿Qué introduce la categoría A10:2025 Mishandling of Exceptional Conditions?"],
    ["¿Qué sucede cuando un servidor se despliega manteniendo cuentas predeterminadas con contraseñas de fábrica?"],
    ["¿De qué manera un atacante compromete un sistema a través de dependencias externas en el desarrollo moderno?"],
]


def asegurar_indice() -> None:
    """Construye el índice si no existe (por ejemplo, en el primer arranque de Spaces)."""
    cliente = chromadb.PersistentClient(path=str(INDEX_DIR))
    try:
        cliente.get_collection(COLECCION)
    except chromadb.errors.NotFoundError:
        construir_indice()


def contexto_de(fragmentos: list[dict]) -> str:
    return "\n\n".join(
        f"[{f['fuente'][:3]} | {f['fuente_seccion']}]\n{f['documento']}" for f in fragmentos
    )


def generar_ollama(prompt: str) -> str:
    r = requests.post(
        "http://localhost:11434/api/generate",
        json={"model": os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b"), "prompt": prompt, "stream": False},
        timeout=600,
    )
    r.raise_for_status()
    return r.json()["response"].strip()


def generar_groq(prompt: str) -> str:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Falta la variable de entorno GROQ_API_KEY.")
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def formatear_fuentes(fragmentos: list[dict]) -> str:
    bloques = []
    for f in fragmentos:
        similitud = 1.0 - f["distancia"]
        bloques.append(
            f"**{f['fuente'][:3]} · {f['fuente_seccion']}** "
            f"(similitud: {similitud:.3f})\n\n{f['documento']}"
        )
    return "\n\n---\n\n".join(bloques)


def responder(pregunta: str) -> tuple[str, str]:
    if not pregunta.strip():
        return "Escribe una pregunta.", ""
    fragmentos = buscar(pregunta, k=3)
    fuentes = formatear_fuentes(fragmentos)
    prompt = PROMPT.format(contexto=contexto_de(fragmentos), pregunta=pregunta)
    try:
        respuesta = generar_groq(prompt) if PROVEEDOR == "groq" else generar_ollama(prompt)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 429:
            return "Límite temporal de la API alcanzado (HTTP 429). Intenta de nuevo en unos segundos.", fuentes
        return f"Error del proveedor LLM ({PROVEEDOR}): {exc}", fuentes
    except requests.RequestException as exc:
        return f"No se pudo conectar con el proveedor LLM ({PROVEEDOR}): {exc}", fuentes
    except RuntimeError as exc:
        return f"Configuración incompleta: {exc}", fuentes
    return respuesta, fuentes


asegurar_indice()

with gr.Blocks(title="OWASP Top 10 2025 · RAG") as demo:
    gr.Markdown("# Consulta OWASP Top 10 2025\nRespuestas basadas en el documento oficial, con sus fuentes.")
    entrada = gr.Textbox(label="Pregunta", placeholder="¿Qué riesgo cubre A01:2025 Broken Access Control?")
    boton = gr.Button("Consultar")
    gr.Examples(examples=EJEMPLOS, inputs=entrada, label="Ejemplos (incluye casos difíciles)")
    gr.Markdown("### Respuesta")
    salida = gr.Markdown()
    gr.Markdown("### Fragmentos recuperados")
    fuentes = gr.Markdown()
    gr.Markdown(f"> {AVISO}")

    boton.click(responder, inputs=entrada, outputs=[salida, fuentes])
    entrada.submit(responder, inputs=entrada, outputs=[salida, fuentes])

if __name__ == "__main__":
    demo.launch()