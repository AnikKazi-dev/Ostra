import hashlib
import math
import re
import uuid
from pathlib import Path
from threading import RLock
from typing import Any

import ollama
import pymupdf as fitz
from qdrant_client import QdrantClient, models

from backend.config import (
    COLLECTION_NAME,
    DATA_DIR,
    LOCAL_HASH_DIMENSION,
    QDRANT_DIR,
    get_local_models,
    ollama_embedding_client,
    ollama_client,
    require_local_model,
)

_client: QdrantClient | None = None
_lock = RLock()
_EMBEDDING_MODEL_FILE = DATA_DIR / "embedding_model.txt"
_POINT_NAMESPACE = uuid.UUID("0d16a765-e0c7-41e9-9d4f-8011f2886820")
_LOCAL_HASH_MODEL = f"local-hash-v1:{LOCAL_HASH_DIMENSION}"
_unsupported_embedding_models: set[str] = set()


def qdrant_client() -> QdrantClient:
    global _client
    with _lock:
        if _client is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            QDRANT_DIR.mkdir(parents=True, exist_ok=True)
            _client = QdrantClient(
                path=str(QDRANT_DIR), force_disable_check_same_thread=True
            )
        return _client


def _embedding_model(chat_model: str) -> str:
    require_local_model(chat_model)
    models_available = get_local_models()
    for name in models_available:
        if name.split(":", 1)[0].casefold() == "nomic-embed-text":
            return name
    return chat_model


def _prepare_collection(dimension: int, embedding_model: str) -> None:
    client = qdrant_client()
    with _lock:
        exists = client.collection_exists(COLLECTION_NAME)
        previous_model = (
            _EMBEDDING_MODEL_FILE.read_text(encoding="utf-8").strip()
            if _EMBEDDING_MODEL_FILE.exists()
            else None
        )
        recreate = False
        if exists:
            info = client.get_collection(COLLECTION_NAME)
            vectors = info.config.params.vectors
            current_dimension = (
                vectors.size
                if isinstance(vectors, models.VectorParams)
                else None
            )
            recreate = (
                current_dimension != dimension
                or (previous_model is not None and previous_model != embedding_model)
            )
        if exists and recreate:
            client.delete_collection(COLLECTION_NAME)
            exists = False
        if not exists:
            client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=models.VectorParams(
                    size=dimension, distance=models.Distance.COSINE
                ),
            )
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _EMBEDDING_MODEL_FILE.write_text(embedding_model, encoding="utf-8")


def _embed(texts: list[str], chat_model: str) -> tuple[str, list[list[float]]]:
    model_name = _embedding_model(chat_model)
    available_models = get_local_models()
    has_nomic = any(
        name.split(":", 1)[0].casefold() == "nomic-embed-text"
        for name in available_models
    )
    saved_backend = (
        _EMBEDDING_MODEL_FILE.read_text(encoding="utf-8").strip()
        if _EMBEDDING_MODEL_FILE.exists()
        else None
    )

    if model_name in _unsupported_embedding_models or (
        not has_nomic and saved_backend == _LOCAL_HASH_MODEL
    ):
        backend_name = _LOCAL_HASH_MODEL
        vectors = [_local_hash_vector(text) for text in texts]
    else:
        try:
            response = ollama_embedding_client().embed(model=model_name, input=texts)
        except ollama.ResponseError as exc:
            unsupported = (
                exc.status_code in (400, 404, 501)
                and "embed" in str(exc).casefold()
            )
            if not unsupported:
                raise
            _unsupported_embedding_models.add(model_name)
            backend_name = _LOCAL_HASH_MODEL
            vectors = [_local_hash_vector(text) for text in texts]
        else:
            backend_name = f"ollama:{model_name}"
            vectors = response.embeddings

    if not vectors:
        raise RuntimeError(f"Embedding backend '{backend_name}' returned no vectors.")
    _prepare_collection(len(vectors[0]), backend_name)
    return backend_name, vectors


def _local_hash_vector(text: str) -> list[float]:
    tokens = re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE)
    features = [(token, 1.0) for token in tokens]
    features.extend(
        (f"{left} {right}", 0.5)
        for left, right in zip(tokens, tokens[1:])
    )
    vector = [0.0] * LOCAL_HASH_DIMENSION
    for feature, weight in features:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "little") % LOCAL_HASH_DIMENSION
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[index] += sign * weight
    magnitude = math.sqrt(sum(value * value for value in vector))
    if magnitude == 0:
        vector[0] = 1.0
    else:
        vector = [value / magnitude for value in vector]
    return vector


def _chunks(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    normalized = text.replace("\x00", "").strip()
    if not normalized:
        return []
    result = []
    start = 0
    while start < len(normalized):
        end = min(start + size, len(normalized))
        chunk = normalized[start:end].strip()
        if chunk:
            result.append(chunk)
        if end == len(normalized):
            break
        start = end - overlap
    return result


def _document_filter(doc_id: str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(
                key="doc_id", match=models.MatchValue(value=doc_id)
            )
        ]
    )


def is_document_indexed(doc_id: str) -> bool:
    client = qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        return False
    points, _ = client.scroll(
        collection_name=COLLECTION_NAME,
        scroll_filter=_document_filter(doc_id),
        limit=1,
        with_payload=False,
        with_vectors=False,
    )
    return bool(points)


def ingest_folder(folder_path: str, chat_model: str) -> dict[str, Any]:
    folder = Path(folder_path).expanduser()
    if not folder.exists() or not folder.is_dir():
        raise ValueError("The selected folder does not exist or is not a directory.")
    require_local_model(chat_model)

    indexed: list[dict[str, Any]] = []
    skipped: list[str] = []
    errors: list[dict[str, str]] = []
    pdf_paths = sorted(
        (path for path in folder.rglob("*") if path.is_file() and path.suffix.casefold() == ".pdf"),
        key=lambda path: str(path).casefold(),
    )

    for pdf_path in pdf_paths:
        try:
            digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
            if is_document_indexed(digest):
                skipped.append(str(pdf_path))
                continue

            with fitz.open(pdf_path) as document:
                page_chunks: list[tuple[int, int, str]] = []
                page_count = len(document)
                for page_index, page in enumerate(document):
                    for chunk in _chunks(page.get_text("text")):
                        page_chunks.append((page_index + 1, len(page_chunks), chunk))

            if not page_chunks:
                errors.append(
                    {"filepath": str(pdf_path), "error": "No extractable text found."}
                )
                continue

            points: list[models.PointStruct] = []
            for batch_start in range(0, len(page_chunks), 32):
                batch = page_chunks[batch_start : batch_start + 32]
                _, embeddings = _embed([item[2] for item in batch], chat_model)
                for (page_num, chunk_index, text), vector in zip(batch, embeddings):
                    point_id = str(
                        uuid.uuid5(_POINT_NAMESPACE, f"{digest}:{chunk_index}")
                    )
                    points.append(
                        models.PointStruct(
                            id=point_id,
                            vector=vector,
                            payload={
                                "doc_id": digest,
                                "filename": pdf_path.name,
                                "filepath": str(pdf_path.resolve()),
                                "page_num": page_num,
                                "page_count": page_count,
                                "chunk_index": chunk_index,
                                "text": text,
                                "sha256": digest,
                            },
                        )
                    )
            with _lock:
                qdrant_client().upsert(
                    collection_name=COLLECTION_NAME, points=points, wait=True
                )
            indexed.append(
                {
                    "doc_id": digest,
                    "filename": pdf_path.name,
                    "filepath": str(pdf_path.resolve()),
                    "page_count": page_count,
                    "chunk_count": len(points),
                }
            )
        except (OSError, fitz.FileDataError, fitz.EmptyFileError, RuntimeError) as exc:
            errors.append({"filepath": str(pdf_path), "error": str(exc)})

    return {
        "indexed": indexed,
        "skipped": skipped,
        "errors": errors,
        "pdf_count": len(pdf_paths),
        "embedding_backend": (
            _EMBEDDING_MODEL_FILE.read_text(encoding="utf-8").strip()
            if _EMBEDDING_MODEL_FILE.exists()
            else None
        ),
    }


def list_documents() -> list[dict[str, Any]]:
    client = qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        return []
    grouped: dict[str, dict[str, Any]] = {}
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=COLLECTION_NAME,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for point in points:
            payload = point.payload or {}
            doc_id = payload.get("doc_id")
            if not doc_id:
                continue
            entry = grouped.setdefault(
                doc_id,
                {
                    "doc_id": doc_id,
                    "filename": payload.get("filename", ""),
                    "filepath": payload.get("filepath", ""),
                    "page_count": payload.get("page_count", 0),
                    "chunk_count": 0,
                    "_pages": set(),
                },
            )
            entry["chunk_count"] += 1
            entry["_pages"].add(payload.get("page_num"))
        if offset is None:
            break
    documents = []
    for entry in grouped.values():
        entry["page_count"] = max(
            entry["page_count"], len(entry.pop("_pages"))
        )
        documents.append(entry)
    return sorted(documents, key=lambda item: item["filename"].casefold())


def delete_document(doc_id: str) -> bool:
    client = qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        return False
    with _lock:
        client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=models.FilterSelector(filter=_document_filter(doc_id)),
            wait=True,
        )
    return True


def retrieve_chunks(
    query: str,
    chat_model: str,
    selected_doc_ids: list[str] | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    _, vectors = _embed([query], chat_model)
    return search_with_vector(vectors[0], selected_doc_ids, limit)


def search_with_vector(
    vector: list[float],
    selected_doc_ids: list[str] | None = None,
    limit: int = 8,
    per_document: bool = False,
) -> list[dict[str, Any]]:
    client = qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        return []

    def search(doc_ids: list[str] | None, count: int) -> list[dict[str, Any]]:
        conditions = []
        if doc_ids:
            conditions.append(
                models.FieldCondition(
                    key="doc_id",
                    match=models.MatchAny(any=doc_ids),
                )
            )
        response = client.query_points(
            collection_name=COLLECTION_NAME,
            query=vector,
            limit=count,
            query_filter=models.Filter(must=conditions) if conditions else None,
            with_payload=True,
        )
        return [
            dict(point.payload or {}, score=point.score)
            for point in response.points
        ]

    if not per_document:
        return search(selected_doc_ids or None, limit)
    document_ids = selected_doc_ids or [item["doc_id"] for item in list_documents()]
    results = []
    for doc_id in document_ids:
        results.extend(search([doc_id], limit))
    return sorted(results, key=lambda item: item.get("score", 0), reverse=True)


def retrieve_per_document(
    query: str,
    chat_model: str,
    selected_doc_ids: list[str] | None,
    limit_per_document: int,
) -> list[dict[str, Any]]:
    _, vectors = _embed([query], chat_model)
    return search_with_vector(
        vectors[0],
        selected_doc_ids,
        limit_per_document,
        per_document=True,
    )
