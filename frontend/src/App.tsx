import { useCallback, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  FileText,
  FolderOpen,
  LoaderCircle,
  MessageSquareText,
  Network,
  PanelRightClose,
  Plus,
  Scale,
  Search,
  ShieldCheck,
  Trash2,
  WandSparkles,
  X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, type Citation, type DocumentInfo, type Health, type Mode, type QueryResult } from "./api";
import "tailwindcss/index.css";

const DEFAULT_FIELDS = "Parties/Entities, Key Dates, Amounts/Metrics, Core Obligations/Findings";
const citationPattern = /\[([^[\],]+),\s*p\.(\d+)\]/g;

function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [model, setModel] = useState("");
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [folderPath, setFolderPath] = useState("");
  const [mode, setMode] = useState<Mode>("ask");
  const [prompt, setPrompt] = useState("");
  const [fieldText, setFieldText] = useState(DEFAULT_FIELDS);
  const [result, setResult] = useState<QueryResult | null>(null);
  const [evidence, setEvidence] = useState<Citation | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const [nextHealth, modelData, docs] = await Promise.all([
        api.health(),
        api.models().catch(() => ({ models: [], default_model: null })),
        api.documents(),
      ]);
      setHealth(nextHealth);
      setModels(modelData.models);
      setModel((current) =>
        current && modelData.models.includes(current)
          ? current
          : modelData.default_model ?? modelData.models[0] ?? "",
      );
      setDocuments(docs);
      setSelectedIds((current) => current.filter((id) => docs.some((doc) => doc.doc_id === id)));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const chooseFolder = async () => {
    setError("");
    try {
      const path = await api.selectFolder();
      if (path) setFolderPath(path);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  };

  const ingest = async () => {
    if (!folderPath.trim()) {
      setError("Choose a folder or enter its full path first.");
      return;
    }
    if (!model) {
      setError("Ollama must be running with an eligible local model installed.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await api.ingest(folderPath.trim(), model);
      setNotice(
        `Indexed ${response.indexed.length} PDF${response.indexed.length === 1 ? "" : "s"}; skipped ${response.skipped.length}.${response.embedding_backend?.startsWith("local-hash") ? " Ollama has no local embedding model, so offline keyword vectors are being used." : ""}`,
      );
      if (response.errors.length) {
        setError(response.errors.map((item) => `${item.filepath}: ${item.error}`).join("\n"));
      }
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  const removeDocument = async (doc: DocumentInfo) => {
    setError("");
    try {
      await api.deleteDocument(doc.doc_id);
      setNotice(`Removed ${doc.filename} from the local index.`);
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  };

  const runQuery = async () => {
    if (!model) {
      setError("Select an installed local Ollama model.");
      return;
    }
    if (!documents.length) {
      setError("Index at least one PDF before starting an agent.");
      return;
    }
    if (mode === "ask" && !prompt.trim()) {
      setError("Enter a question for the Ask agent.");
      return;
    }
    if (mode === "compare" && selectedIds.length < 2) {
      setError("Select at least two documents for comparison.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    setEvidence(null);
    try {
      const response = await api.query({
        mode,
        query: prompt.trim(),
        selected_doc_ids: selectedIds,
        model,
        extract_fields:
          mode === "extract"
            ? fieldText.split(",").map((field) => field.trim()).filter(Boolean)
            : undefined,
      });
      setResult(response);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };

  const markedDown = useMemo(() => {
    if (!result) return "";
    return result.answer_markdown.replace(citationPattern, (match, filename: string, page: string) => {
      const index = result.citations.findIndex(
        (citation) =>
          citation.filename === filename.trim() && citation.page_num === Number(page),
      );
      return index < 0 ? match : `[${match}](#evidence-${index})`;
    });
  }, [result]);

  const toggleDocument = (docId: string) => {
    setSelectedIds((current) =>
      current.includes(docId) ? current.filter((id) => id !== docId) : [...current, docId],
    );
  };

  return (
    <div className="flex h-screen min-h-[680px] flex-col overflow-hidden bg-zinc-950 text-zinc-100">
      <header className="flex h-16 shrink-0 items-center justify-between border-b border-zinc-800 px-6">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-300">
            <WandSparkles size={19} />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-wide">Ostra</div>
            <div className="text-[11px] text-zinc-500">Local document intelligence</div>
          </div>
        </div>
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300">
            <ShieldCheck size={14} />
            100% Offline • Air-Gapped Local Mode
          </div>
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className={`h-2 w-2 rounded-full ${health?.ollama_available ? "bg-emerald-400" : "bg-red-400"}`} />
            Ollama {health?.ollama_available ? "connected" : "disconnected"}
          </div>
        </div>
      </header>

      {(!health?.ollama_available || models.length === 0) && (
        <div className="flex items-center gap-2 border-b border-amber-500/20 bg-amber-500/10 px-6 py-2.5 text-xs text-amber-200">
          <AlertTriangle size={15} />
          {!health?.ollama_available
            ? "Ollama is unreachable. Start the local Ollama service at 127.0.0.1:11434."
            : "No eligible local model is installed. Pull a local model such as qwen3.5:4b."}
        </div>
      )}

      <main className="grid min-h-0 flex-1 grid-cols-[290px_minmax(420px,1fr)_350px]">
        <aside className="flex min-h-0 flex-col border-r border-zinc-800 bg-zinc-900/35">
          <div className="border-b border-zinc-800 p-5">
            <div className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-400">
              <FolderOpen size={15} /> Document library
            </div>
            <button
              onClick={() => void chooseFolder()}
              className="flex w-full items-center justify-center gap-2 rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-2.5 text-sm font-medium hover:border-zinc-600 hover:bg-zinc-750"
            >
              <FolderOpen size={16} /> Select PDF Folder
            </button>
            <div className="mt-2 flex gap-2">
              <input
                value={folderPath}
                onChange={(event) => setFolderPath(event.target.value)}
                placeholder="Or enter a folder path"
                aria-label="PDF folder path"
                className="min-w-0 flex-1 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs text-zinc-200 outline-none placeholder:text-zinc-600 focus:border-indigo-500/70"
              />
              <button
                onClick={() => void ingest()}
                disabled={busy || !folderPath.trim()}
                title="Index folder"
                className="flex w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-500 text-white hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {busy ? <LoaderCircle size={16} className="animate-spin" /> : <Plus size={17} />}
              </button>
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-4">
            <div className="mb-3 flex items-center justify-between px-1 text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
              <span>Indexed PDFs</span>
              <span>{documents.length}</span>
            </div>
            {documents.length === 0 ? (
              <div className="rounded-xl border border-dashed border-zinc-800 px-4 py-8 text-center">
                <FileText size={22} className="mx-auto mb-2 text-zinc-600" />
                <p className="text-xs text-zinc-500">No PDFs indexed yet.</p>
                <p className="mt-1 text-[11px] text-zinc-600">Choose a folder to begin locally.</p>
              </div>
            ) : (
              <div className="space-y-1">
                {documents.map((doc) => (
                  <div
                    key={doc.doc_id}
                    className="group flex items-start gap-2 rounded-lg px-2 py-2.5 hover:bg-zinc-800/70"
                  >
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(doc.doc_id)}
                      onChange={() => toggleDocument(doc.doc_id)}
                      aria-label={`Select ${doc.filename}`}
                      className="mt-1 accent-indigo-500"
                    />
                    <FileText size={15} className="mt-0.5 shrink-0 text-zinc-500" />
                    <button
                      className="min-w-0 flex-1 text-left"
                      title={doc.filepath}
                      onClick={() => toggleDocument(doc.doc_id)}
                    >
                      <span className="block truncate text-xs font-medium text-zinc-200">{doc.filename}</span>
                      <span className="mt-1 block text-[10px] text-zinc-500">
                        {doc.page_count} pages · {doc.chunk_count} chunks
                      </span>
                    </button>
                    <button
                      onClick={() => void removeDocument(doc)}
                      title={`Delete ${doc.filename}`}
                      className="rounded p-1 text-zinc-600 opacity-0 hover:bg-red-500/10 hover:text-red-300 group-hover:opacity-100"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="border-t border-zinc-800 p-4">
            <label htmlFor="model" className="mb-2 block text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
              Local reasoning model
            </label>
            <div className="relative">
              <select
                id="model"
                value={model}
                onChange={(event) => setModel(event.target.value)}
                disabled={!models.length}
                className="w-full appearance-none rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2.5 pr-8 text-xs text-zinc-200 outline-none focus:border-indigo-500/70 disabled:opacity-50"
              >
                {models.map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
              <ChevronDown size={14} className="pointer-events-none absolute right-3 top-3 text-zinc-500" />
            </div>
            <div className="mt-2 text-[10px] text-zinc-600">Cloud and remote-host models are blocked.</div>
          </div>
        </aside>

        <section className="flex min-h-0 flex-col">
          <div className="flex items-center gap-1 border-b border-zinc-800 px-6 pt-4">
            <ModeTab active={mode === "ask"} onClick={() => setMode("ask")} icon={<MessageSquareText size={15} />} label="Ask" />
            <ModeTab active={mode === "extract"} onClick={() => setMode("extract")} icon={<Search size={15} />} label="Extract" />
            <ModeTab active={mode === "compare"} onClick={() => setMode("compare")} icon={<Scale size={15} />} label="Compare" />
            <span className="ml-auto pb-3 text-[11px] text-zinc-600">
              {selectedIds.length ? `${selectedIds.length} selected` : "Searching all documents"}
            </span>
          </div>

          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-8 py-7">
            <div className="mx-auto flex w-full max-w-4xl flex-1 flex-col">
              <div className="mb-7">
                <div className="mb-2 flex items-center gap-2 text-xl font-semibold text-zinc-100">
                  {mode === "ask" && <><MessageSquareText size={20} className="text-indigo-300" /> Grounded Q&amp;A</>}
                  {mode === "extract" && <><Search size={20} className="text-indigo-300" /> Structured extraction</>}
                  {mode === "compare" && <><Network size={20} className="text-indigo-300" /> Cross-document comparison</>}
                </div>
                <p className="text-sm text-zinc-500">
                  {mode === "ask" && "Ask questions and get answers grounded in your selected PDFs."}
                  {mode === "extract" && "Extract consistent fields from each selected document."}
                  {mode === "compare" && "Find agreements, differences, and unique values across documents."}
                </p>
              </div>

              {mode === "extract" && (
                <label className="mb-3 block">
                  <span className="mb-1.5 block text-xs font-medium text-zinc-400">Fields to extract (comma-separated)</span>
                  <input
                    value={fieldText}
                    onChange={(event) => setFieldText(event.target.value)}
                    className="w-full rounded-xl border border-zinc-800 bg-zinc-900/70 px-4 py-3 text-sm text-zinc-200 outline-none placeholder:text-zinc-600 focus:border-indigo-500/60"
                  />
                </label>
              )}

              <div className="mb-5">
                <textarea
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") void runQuery();
                  }}
                  rows={mode === "ask" ? 3 : 2}
                  placeholder={
                    mode === "ask"
                      ? "Ask a question about your documents…"
                      : mode === "extract"
                        ? "Optional focus or extraction instructions…"
                        : "Optional comparison focus…"
                  }
                  className="w-full resize-y rounded-xl border border-zinc-800 bg-zinc-900/70 px-4 py-3.5 text-sm leading-6 text-zinc-200 outline-none placeholder:text-zinc-600 focus:border-indigo-500/60"
                />
                <div className="mt-2 flex items-center justify-between">
                  <span className="text-[11px] text-zinc-600">Ctrl/⌘ + Enter to run</span>
                  <button
                    onClick={() => void runQuery()}
                    disabled={busy || !documents.length || !model}
                    className="flex items-center gap-2 rounded-lg bg-indigo-500 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-indigo-950/30 hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {busy ? <LoaderCircle size={14} className="animate-spin" /> : <WandSparkles size={14} />}
                    {busy ? "Working…" : "Run local agent"}
                  </button>
                </div>
              </div>

              {(error || notice) && (
                <div className={`mb-4 flex items-start gap-2 whitespace-pre-wrap rounded-lg border px-3 py-2.5 text-xs ${error ? "border-red-500/20 bg-red-500/5 text-red-300" : "border-emerald-500/20 bg-emerald-500/5 text-emerald-300"}`}>
                  {error ? <AlertTriangle size={14} className="mt-0.5 shrink-0" /> : <Check size={14} className="mt-0.5 shrink-0" />}
                  <span>{error || notice}</span>
                  <button onClick={() => { setError(""); setNotice(""); }} className="ml-auto shrink-0 opacity-60 hover:opacity-100" aria-label="Dismiss message">
                    <X size={14} />
                  </button>
                </div>
              )}

              <div className="min-h-48 flex-1 rounded-xl border border-zinc-800 bg-zinc-900/35 p-5">
                {result ? (
                  <div className="prose prose-invert prose-sm max-w-none prose-headings:font-semibold prose-a:text-indigo-300 prose-table:text-xs prose-th:border-zinc-700 prose-td:border-zinc-800 prose-strong:text-zinc-200">
                    <ReactMarkdown
                      remarkPlugins={[remarkGfm]}
                      components={{
                        a: ({ href, children }) => {
                          const prefix = "#evidence-";
                          const index = href?.startsWith(prefix)
                            ? Number(href.slice(prefix.length))
                            : -1;
                          const citation =
                            Number.isInteger(index) && index >= 0
                              ? result.citations[index]
                              : undefined;
                          if (citation) {
                            return (
                              <button
                                type="button"
                                aria-label={`Show evidence from ${citation.filename}, page ${citation.page_num}`}
                                onClick={(event) => {
                                  event.preventDefault();
                                  event.stopPropagation();
                                  setEvidence(citation);
                                }}
                                className="mx-0.5 inline-flex cursor-pointer items-center rounded-md border border-indigo-400/25 bg-indigo-400/10 px-1.5 py-0.5 text-[11px] font-medium text-indigo-200 no-underline hover:border-indigo-300/50 hover:bg-indigo-400/20"
                              >
                                {children}
                              </button>
                            );
                          }
                          return <span>{children}</span>;
                        },
                      }}
                    >
                      {markedDown}
                    </ReactMarkdown>
                  </div>
                ) : (
                  <div className="flex h-full min-h-40 flex-col items-center justify-center text-center">
                    <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-2xl border border-zinc-800 bg-zinc-900 text-zinc-500">
                      <MessageSquareText size={20} />
                    </div>
                    <p className="text-sm font-medium text-zinc-400">Your grounded result appears here</p>
                    <p className="mt-1 text-xs text-zinc-600">Citations link directly to the indexed source text.</p>
                  </div>
                )}
              </div>
              <div className="mt-3 flex items-center gap-1.5 text-[10px] text-zinc-600">
                <ShieldCheck size={12} /> Queries and document data stay on this device.
              </div>
            </div>
          </div>
        </section>

        <aside className="flex min-h-0 flex-col border-l border-zinc-800 bg-zinc-900/25">
          <div className="flex h-[57px] shrink-0 items-center justify-between border-b border-zinc-800 px-5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-400">
              <FileText size={15} /> Evidence
            </div>
            {evidence && (
              <button onClick={() => setEvidence(null)} className="rounded p-1 text-zinc-500 hover:bg-zinc-800 hover:text-zinc-200" aria-label="Close evidence">
                <PanelRightClose size={15} />
              </button>
            )}
          </div>
          {evidence ? (
            <div className="min-h-0 flex-1 overflow-y-auto p-5">
              <div className="mb-4 inline-flex items-center gap-1.5 rounded-md border border-indigo-400/20 bg-indigo-400/10 px-2 py-1 text-[11px] font-medium text-indigo-200">
                <FileText size={12} /> {evidence.filename} · p.{evidence.page_num}
              </div>
              <div className="mb-4 break-all rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 text-[11px] leading-5 text-zinc-500">
                {evidence.filepath}
              </div>
              <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Source excerpt</div>
              <div className="whitespace-pre-wrap rounded-xl border border-zinc-800 bg-zinc-950/60 p-4 text-xs leading-6 text-zinc-300">
                {evidence.text}
              </div>
              <div className="mt-3 text-[10px] text-zinc-600">Chunk {evidence.chunk_index + 1} · exact indexed text</div>
            </div>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
              <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl border border-zinc-800 bg-zinc-900 text-zinc-600">
                <FileText size={18} />
              </div>
              <p className="text-xs font-medium text-zinc-400">Source evidence</p>
              <p className="mt-1.5 text-[11px] leading-5 text-zinc-600">
                Click any citation in an agent response to inspect its exact PDF excerpt.
              </p>
            </div>
          )}
        </aside>
      </main>
    </div>
  );
}

function ModeTab({
  active,
  onClick,
  icon,
  label,
}: {
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}) {
  return (
    <button
      onClick={onClick}
      className={`flex items-center gap-2 border-b-2 px-4 pb-3 text-xs font-medium transition-colors ${
        active
          ? "border-indigo-400 text-indigo-200"
          : "border-transparent text-zinc-500 hover:text-zinc-300"
      }`}
    >
      {icon}{label}
    </button>
  );
}

export default App;

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("Ostra UI root element was not found.");
}
createRoot(rootElement).render(<App />);
