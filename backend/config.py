import os
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["DO_NOT_TRACK"] = "1"
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from pathlib import Path

import ollama

if getattr(sys, "frozen", False):
    ROOT_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT_DIR))
    DATA_HOME = Path(os.environ.get("LOCALAPPDATA", ROOT_DIR)) / "Ostra"
    DATA_DIR = DATA_HOME / "ostra_data"
else:
    ROOT_DIR = Path(__file__).resolve().parents[1]
    BUNDLE_DIR = ROOT_DIR
    DATA_DIR = ROOT_DIR / "ostra_data"

FRONTEND_DIR = BUNDLE_DIR / "frontend_dist"
QDRANT_DIR = DATA_DIR / "qdrant"
OLLAMA_HOST = "http://127.0.0.1:11434"
OLLAMA_CHAT_TIMEOUT = 300.0
OLLAMA_EMBED_TIMEOUT = 300.0
LOCAL_HASH_DIMENSION = 1024
COLLECTION_NAME = "ostra_documents"
DEFAULT_EXTRACT_FIELDS = [
    "Parties/Entities",
    "Key Dates",
    "Amounts/Metrics",
    "Core Obligations/Findings",
]

_ollama_client = None
_ollama_chat_client = None
_ollama_embedding_client = None


class CloudModelDenied(ValueError):
    pass


class LocalModelUnavailable(ValueError):
    pass


def is_cloud_model(model_name: str) -> bool:
    lowered = model_name.strip().lower()
    return (
        lowered.endswith(":cloud")
        or "remote_host" in lowered
        or "remote_model" in lowered
    )


def ollama_client() -> ollama.Client:
    global _ollama_client
    if _ollama_client is None:
        _ollama_client = ollama.Client(host=OLLAMA_HOST, timeout=10.0)
    return _ollama_client


def ollama_chat_client() -> ollama.Client:
    global _ollama_chat_client
    if _ollama_chat_client is None:
        _ollama_chat_client = ollama.Client(
            host=OLLAMA_HOST, timeout=OLLAMA_CHAT_TIMEOUT
        )
    return _ollama_chat_client


def ollama_embedding_client() -> ollama.Client:
    global _ollama_embedding_client
    if _ollama_embedding_client is None:
        _ollama_embedding_client = ollama.Client(
            host=OLLAMA_HOST, timeout=OLLAMA_EMBED_TIMEOUT
        )
    return _ollama_embedding_client


def get_local_models() -> list[str]:
    response = ollama_client().list()
    names = []
    for model in response.models:
        name = getattr(model, "model", None) or getattr(model, "name", None)
        if name and not is_cloud_model(name):
            names.append(name)
    return sorted(set(names), key=str.casefold)


def choose_default_model(models: list[str]) -> str | None:
    for preferred in ("qwen3.5:4b", "gemma4:12b"):
        if preferred in models:
            return preferred
    return models[0] if models else None


def require_local_model(model_name: str) -> str:
    if is_cloud_model(model_name):
        raise CloudModelDenied("Cloud and remote Ollama models are blocked.")
    models = get_local_models()
    if model_name not in models:
        raise LocalModelUnavailable(
            f"Model '{model_name}' is not installed as a local Ollama model."
        )
    return model_name
