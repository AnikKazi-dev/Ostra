import json
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.config import (
    DEFAULT_EXTRACT_FIELDS,
    ollama_chat_client,
    require_local_model,
)
from backend.ingestion import (
    list_documents,
    retrieve_chunks,
    retrieve_per_document,
)


class AgentState(TypedDict, total=False):
    mode: Literal["ask", "extract", "compare"]
    query: str
    selected_doc_ids: list[str]
    model: str
    extract_fields: list[str]
    retrieved_chunks: list[dict[str, Any]]
    answer_markdown: str
    structured_json: Any
    citations: list[dict[str, Any]]


def _citation(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "filename": chunk.get("filename", "Unknown document"),
        "filepath": chunk.get("filepath", ""),
        "page_num": chunk.get("page_num", 0),
        "chunk_index": chunk.get("chunk_index", 0),
        "text": chunk.get("text", ""),
    }


def _label(chunk: dict[str, Any]) -> str:
    return f"[{chunk.get('filename', 'Unknown document')}, p.{chunk.get('page_num', '?')}]"


def _context(chunks: list[dict[str, Any]]) -> str:
    return "\n\n".join(f"{_label(chunk)}\n{chunk.get('text', '')}" for chunk in chunks)


def _chat(model: str, system_prompt: str, user_prompt: str, json_mode: bool = False) -> str:
    require_local_model(model)
    parameters: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if json_mode:
        parameters["format"] = "json"
    response = ollama_chat_client().chat(**parameters)
    return response.message.content


def _router(state: AgentState) -> AgentState:
    require_local_model(state["model"])
    return state


def _retriever(state: AgentState) -> AgentState:
    mode = state["mode"]
    query = state.get("query", "").strip()
    selected = state.get("selected_doc_ids", [])
    if mode == "compare":
        if not selected:
            raise ValueError("Select at least two documents to compare.")
        if len(set(selected)) < 2:
            raise ValueError("Select at least two different documents to compare.")
        chunks = retrieve_per_document(
            query or "Key terms, obligations, dates, amounts, and findings",
            state["model"],
            selected,
            limit_per_document=4,
        )
    elif mode == "extract":
        fields = state.get("extract_fields") or DEFAULT_EXTRACT_FIELDS
        docs = selected or [item["doc_id"] for item in list_documents()]
        chunks = retrieve_per_document(
            query or f"Extract these fields: {', '.join(fields)}",
            state["model"],
            docs,
            limit_per_document=5,
        )
    else:
        chunks = retrieve_chunks(
            query,
            state["model"],
            selected or None,
            limit=8,
        )
    return {"retrieved_chunks": chunks}


def _ask_agent(state: AgentState) -> AgentState:
    chunks = state.get("retrieved_chunks", [])
    if not chunks:
        return {
            "answer_markdown": "Not found in the selected documents.",
            "structured_json": None,
        }
    answer = _chat(
        state["model"],
        "Answer only using the supplied document excerpts. Include a citation in the exact "
        "[filename, p.X] format for every factual claim. Do not invent details. If the "
        "excerpts do not support an answer, reply exactly: "
        '"Not found in the selected documents."',
        f"Question:\n{state.get('query', '')}\n\nDocument excerpts:\n{_context(chunks)}",
    )
    return {"answer_markdown": answer, "structured_json": None}


def _extract_agent(state: AgentState) -> AgentState:
    chunks = state.get("retrieved_chunks", [])
    fields = state.get("extract_fields") or DEFAULT_EXTRACT_FIELDS
    if not chunks:
        empty_result = {
            "documents": [],
            "fields": fields,
            "message": "Not found in the selected documents.",
        }
        return {
            "structured_json": empty_result,
            "answer_markdown": "Not found in the selected documents.",
        }

    grouped: dict[str, list[dict[str, Any]]] = {}
    for chunk in chunks:
        grouped.setdefault(chunk["doc_id"], []).append(chunk)

    extracted: list[dict[str, Any]] = []
    allowed_labels = {_label(chunk) for chunk in chunks}
    for doc_id, doc_chunks in grouped.items():
        labels = list(dict.fromkeys(_label(chunk) for chunk in doc_chunks))
        output = _chat(
            state["model"],
            "Extract only facts explicitly supported by the excerpts. Return a JSON object "
            'with exactly the requested field names; each value must have "value" (a string, '
            'or "Not found in the selected documents.") and "citations" (an array of exact '
            "citation labels from the excerpts). Do not use any other citation labels.",
            f"Requested fields: {json.dumps(fields)}\nAllowed citations: {json.dumps(labels)}"
            f"\n\nExcerpts:\n{_context(doc_chunks)}",
            json_mode=True,
        )
        parsed = json.loads(output)
        filename = doc_chunks[0].get("filename", "Unknown document")
        normalized: dict[str, Any] = {
            "doc_id": doc_id,
            "filename": filename,
            "fields": {},
        }
        for field in fields:
            item = parsed.get(field, {})
            value = item.get("value", "Not found in the selected documents.")
            cited = [
                label
                for label in item.get("citations", [])
                if label in allowed_labels and label in labels
            ]
            normalized["fields"][field] = {
                "value": str(value),
                "citations": cited,
            }
        extracted.append(normalized)

    structured = {"documents": extracted}
    rows = ["| Document | Field | Extracted value |", "| --- | --- | --- |"]
    for document in extracted:
        for field in fields:
            item = document["fields"][field]
            citations = " ".join(item["citations"])
            value = item["value"].replace("|", "\\|").replace("\n", " ")
            rows.append(
                f"| {document['filename']} | {field} | {value} {citations} |"
            )
    return {"structured_json": structured, "answer_markdown": "\n".join(rows)}


def _compare_agent(state: AgentState) -> AgentState:
    chunks = state.get("retrieved_chunks", [])
    if not chunks:
        return {
            "answer_markdown": "Not found in the selected documents.",
            "structured_json": None,
        }
    answer = _chat(
        state["model"],
        "Compare only the supplied document excerpts. Return a Markdown table with "
        "sections or rows for Agreements, Contradictions/Differences, and Unique "
        "Clauses/Values. Cite every factual statement using exact [filename, p.X] labels. "
        "Do not infer missing information.",
        f"Comparison request:\n{state.get('query', '') or 'Compare the selected documents.'}"
        f"\n\nDocument excerpts:\n{_context(chunks)}",
    )
    return {"answer_markdown": answer, "structured_json": None}


def _build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("router", _router)
    graph.add_node("retriever", _retriever)
    graph.add_node("ask_agent", _ask_agent)
    graph.add_node("extract_agent", _extract_agent)
    graph.add_node("compare_agent", _compare_agent)
    graph.add_edge(START, "router")
    graph.add_edge("router", "retriever")
    graph.add_conditional_edges(
        "retriever",
        lambda state: state["mode"],
        {
            "ask": "ask_agent",
            "extract": "extract_agent",
            "compare": "compare_agent",
        },
    )
    graph.add_edge("ask_agent", END)
    graph.add_edge("extract_agent", END)
    graph.add_edge("compare_agent", END)
    return graph.compile()


_pipeline = _build_graph()


def run_pipeline(
    mode: Literal["ask", "extract", "compare"],
    query: str,
    selected_doc_ids: list[str],
    model: str,
    extract_fields: list[str] | None = None,
) -> dict[str, Any]:
    require_local_model(model)
    state: AgentState = {
        "mode": mode,
        "query": query,
        "selected_doc_ids": selected_doc_ids,
        "model": model,
        "extract_fields": extract_fields or DEFAULT_EXTRACT_FIELDS,
        "retrieved_chunks": [],
        "answer_markdown": "",
        "structured_json": None,
        "citations": [],
    }
    result = _pipeline.invoke(state)
    return {
        "mode": mode,
        "answer_markdown": result.get("answer_markdown", ""),
        "structured_json": result.get("structured_json"),
        "citations": [
            _citation(chunk) for chunk in result.get("retrieved_chunks", [])
        ],
    }
