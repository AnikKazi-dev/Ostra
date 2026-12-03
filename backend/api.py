from typing import Literal

import httpx
import ollama
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.agents import run_pipeline
from backend.config import (
    DATA_DIR,
    CloudModelDenied,
    LocalModelUnavailable,
    choose_default_model,
    get_local_models,
    is_cloud_model,
    require_local_model,
)
from backend.ingestion import delete_document, ingest_folder, list_documents


class IngestRequest(BaseModel):
    folder_path: str = Field(min_length=1)
    model: str | None = None


class QueryRequest(BaseModel):
    mode: Literal["ask", "extract", "compare"]
    query: str = Field(default="", max_length=10000)
    selected_doc_ids: list[str] = Field(default_factory=list)
    model: str | None = None
    extract_fields: list[str] | None = None


app = FastAPI(title="Ostra Offline Document Analyzer", docs_url=None, redoc_url=None)


def _ollama_error(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail=f"Local Ollama is unavailable at 127.0.0.1:11434: {exc}",
    )


def _resolve_model(requested: str | None) -> str:
    if requested and is_cloud_model(requested):
        raise HTTPException(
            status_code=403,
            detail="Cloud and remote Ollama models are blocked.",
        )
    try:
        models = get_local_models()
    except (httpx.HTTPError, ollama.ResponseError) as exc:
        raise _ollama_error(exc) from exc
    selected = requested or choose_default_model(models)
    if not selected:
        raise HTTPException(
            status_code=503,
            detail="Ollama is running, but no eligible local model is installed.",
        )
    try:
        return require_local_model(selected)
    except CloudModelDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LocalModelUnavailable as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/health")
async def health():
    try:
        models = await run_in_threadpool(get_local_models)
        return {
            "ok": True,
            "ollama_available": True,
            "local_model_count": len(models),
            "default_model": choose_default_model(models),
            "offline": True,
        }
    except (httpx.HTTPError, ollama.ResponseError) as exc:
        return {
            "ok": True,
            "ollama_available": False,
            "local_model_count": 0,
            "default_model": None,
            "offline": True,
            "error": str(exc),
        }


@app.get("/api/models")
async def models_endpoint():
    try:
        models = await run_in_threadpool(get_local_models)
    except (httpx.HTTPError, ollama.ResponseError) as exc:
        raise _ollama_error(exc) from exc
    return {
        "models": models,
        "default_model": choose_default_model(models),
    }


@app.get("/api/documents")
async def documents_endpoint():
    return await run_in_threadpool(list_documents)


@app.post("/api/ingest")
async def ingest_endpoint(request: IngestRequest):
    model = _resolve_model(request.model)
    try:
        return await run_in_threadpool(ingest_folder, request.folder_path, model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (httpx.HTTPError, ollama.ResponseError) as exc:
        raise HTTPException(status_code=502, detail=f"Local Ollama request failed: {exc}") from exc


@app.delete("/api/documents/{doc_id}")
async def delete_endpoint(doc_id: str):
    if len(doc_id) != 64 or any(char not in "0123456789abcdef" for char in doc_id):
        raise HTTPException(status_code=400, detail="Invalid document identifier.")
    deleted = await run_in_threadpool(delete_document, doc_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="No indexed documents were found.")
    return {"deleted": doc_id}


@app.post("/api/query")
async def query_endpoint(request: QueryRequest):
    if request.mode == "ask" and not request.query.strip():
        raise HTTPException(status_code=422, detail="Enter a question.")
    if request.mode == "compare" and len(set(request.selected_doc_ids)) < 2:
        raise HTTPException(
            status_code=422, detail="Select at least two different documents to compare."
        )
    model = _resolve_model(request.model)
    try:
        return await run_in_threadpool(
            run_pipeline,
            request.mode,
            request.query,
            request.selected_doc_ids,
            model,
            request.extract_fields,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (httpx.HTTPError, ollama.ResponseError) as exc:
        raise HTTPException(status_code=502, detail=f"Local Ollama request failed: {exc}") from exc


frontend_dist = DATA_DIR.parent / "frontend_dist"
if frontend_dist.is_dir() and (frontend_dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
