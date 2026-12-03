export type Mode = "ask" | "extract" | "compare";

export interface Health {
  ok: boolean;
  ollama_available: boolean;
  local_model_count: number;
  default_model: string | null;
  offline: boolean;
  error?: string;
}

export interface DocumentInfo {
  doc_id: string;
  filename: string;
  filepath: string;
  page_count: number;
  chunk_count: number;
}

export interface Citation {
  filename: string;
  filepath: string;
  page_num: number;
  chunk_index: number;
  text: string;
}

export interface QueryResult {
  mode: Mode;
  answer_markdown: string;
  structured_json: unknown;
  citations: Citation[];
}

declare global {
  interface Window {
    pywebview?: {
      api?: {
        select_folder: () => Promise<string | null>;
      };
    };
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `Local API request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<Health>("/api/health"),
  models: () =>
    request<{ models: string[]; default_model: string | null }>("/api/models"),
  documents: () => request<DocumentInfo[]>("/api/documents"),
  ingest: (folder_path: string, model: string) =>
    request<{
      indexed: DocumentInfo[];
      skipped: string[];
      errors: Array<{ filepath: string; error: string }>;
      embedding_backend: string | null;
    }>(
      "/api/ingest",
      { method: "POST", body: JSON.stringify({ folder_path, model }) },
    ),
  deleteDocument: (docId: string) =>
    request<{ deleted: string }>(`/api/documents/${encodeURIComponent(docId)}`, {
      method: "DELETE",
    }),
  query: (input: {
    mode: Mode;
    query: string;
    selected_doc_ids: string[];
    model: string;
    extract_fields?: string[];
  }) =>
    request<QueryResult>("/api/query", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  selectFolder: async (): Promise<string | null> => {
    if (!window.pywebview?.api?.select_folder) return null;
    return window.pywebview.api.select_folder();
  },
};
