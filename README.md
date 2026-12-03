# Ostra

Ostra is an offline, local Retrieval-Augmented Generation (RAG) application for
searching and analyzing PDF collections with Ollama. It retrieves relevant
passages from its local Qdrant index and supplies them as context to local
language models for grounded, cited responses. Ostra uses a native WebView2
window, a React interface, a FastAPI backend, and LangGraph agents.

During normal app use, PDF text and prompts are sent only to the Ollama service
on `127.0.0.1`. Ostra filters cloud/remote model names and rejects requests for
them. Python and JavaScript dependencies and Ollama models must be installed
before use; installing or pulling them can require an internet connection.
For a fully disconnected setup, prepare those dependencies and local models
ahead of time.

Ostra is designed to support local data processing, but software alone cannot
guarantee GDPR compliance. The organization operating it remains responsible
for its lawful basis, retention policy, access controls, and other obligations.

## Features

- Recursively ingest PDFs from a folder, extract text page by page, and split it
  into overlapping chunks.
- Deduplicate documents by SHA-256 and persist the index in local Qdrant files.
- Ask grounded questions, extract requested fields per document, or compare
  selected documents.
- Include `[filename, p.X]` citations in agent responses. Click a citation to
  inspect its indexed text, page number, and source path in the Evidence panel.
- Select which indexed PDFs an agent may use; compare mode requires at least
  two selected documents.
- Remove a document from the local index using the delete button in the sidebar.

## Screenshots

These screenshots use fictional sample document names and excerpts.

### Light theme

![Ostra in Light theme](screenshots/light-mode.png)

### Dark theme

![Ostra in Dark theme](screenshots/dark-mode.png)

Ollama `nomic-embed-text` is used when installed locally. Some Ollama chat models
do not provide embedding vectors. When Ollama reports that embedding is
unsupported, Ostra falls back to local hashed keyword vectors so indexing and
retrieval can still work without network access. This fallback is less
semantically capable than a dedicated embedding model. To use semantic
embeddings, install `nomic-embed-text` before going offline.

## Requirements

- Windows 10 or 11.
- Python 3.11 or newer.
- Node.js 20 LTS or newer, with npm.
- Microsoft Edge WebView2 Runtime.
- Ollama for Windows, running at `http://127.0.0.1:11434`.
- At least one local Ollama chat model, such as `qwen3.5:4b` or
  `gemma4:12b`.

Ostra has been tested on an RTX 4070 SUPER with 12 GB of VRAM, but does not
require that GPU. Inference may be slower on other hardware.

## Install and run

Open PowerShell and clone the repository:

```powershell
git clone https://github.com/AnikKazi-dev/Ostra.git
cd Ostra\ostra
```

Create and activate a Python virtual environment, then install the backend:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If PowerShell prevents virtual-environment activation, run the environment's
Python executable directly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Build the static frontend bundle:

```powershell
Set-Location frontend
npm install
npm run build
Set-Location ..
```

Make sure Ollama is running. If it is not already running as a Windows
background service, start it in another PowerShell window:

```powershell
ollama serve
```

Install at least one local chat model. These commands download models and
therefore require network access; skip them if the models are already installed.

```powershell
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
```

`nomic-embed-text` is optional; without it, Ostra uses its local keyword-vector
fallback if the selected Ollama chat model cannot create embeddings.

Launch the desktop app from the `ostra` directory:

```powershell
python desktop.py
```

The app starts a local API on an available loopback port and opens the Ostra
desktop window. Keep Ollama running while using Ostra.

## Build a Windows executable

The packaged executable includes the Python application and built frontend.
Ollama and the Microsoft Edge WebView2 Runtime remain separate requirements.

Create and activate a virtual environment, then install the build dependencies:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-build.txt
```

Run the build script from the `ostra` directory. It installs frontend
dependencies if needed, builds the frontend, and writes the one-file executable
to `release\Ostra.exe`.

```powershell
.\build-release.ps1
```

The packaged app stores its Qdrant index under
`%LOCALAPPDATA%\Ostra\ostra_data`. To start it, double-click `release\Ostra.exe`.
Ollama must be running with at least one local chat model installed.

Before redistributing the executable, review the licenses of its bundled
dependencies. PyMuPDF is offered under AGPLv3 or a commercial license; Ostra's
MIT license does not replace those dependency terms.

## Use the app

1. Click **Select PDF Folder**, or enter the folder's full path and click **+**.
2. Wait for indexing to finish. The indexed PDF count and per-document page and
   chunk counts appear in the sidebar. Individual PDFs with no extractable text
   are reported as errors.
3. Choose a local reasoning model. Cloud and remote Ollama model names are
   excluded from this list.
4. Choose a mode:
   - **Ask**: enter a question about the selected PDFs. With no PDFs selected,
     the agent searches the entire index.
   - **Extract**: optionally edit the comma-separated fields and run extraction.
   - **Compare**: select at least two PDFs, then compare them.
5. Click **Run local agent**. Click any citation in the response to open its
   source excerpt in the Evidence panel.

The Evidence panel displays the text extracted and indexed for that citation;
it does not open the PDF or highlight text inside a PDF viewer.

## Local data and privacy

- In a source run, the Qdrant database and embedding-backend marker are stored
  under `ostra_data\` beside `desktop.py`. The packaged app stores them under
  `%LOCALAPPDATA%\Ostra\ostra_data`.
- Original PDFs are read from their selected locations and are not copied into
  the Qdrant database. Extracted chunks and source paths are stored in the local
  index.
- The backend binds to `127.0.0.1`; Ollama requests also target
  `127.0.0.1:11434`.
- Offline-related environment flags are set before application imports.
  LangSmith tracing and anonymized telemetry are disabled.
- `ostra_data\` contains your local index. Do not share it unless you intend to
  share the indexed document text and source metadata.

## Troubleshooting

### Ollama shows as disconnected

Check that the Ollama service is running and responds locally:

```powershell
Invoke-RestMethod http://127.0.0.1:11434/api/tags
```

If Ollama is already running in the Windows tray, do not start a second
`ollama serve` process.

### No local model is available

List locally installed models and install a chat model if needed:

```powershell
ollama list
ollama pull qwen3.5:4b
```

Restart Ostra after installing a model if it is not shown in the model menu.

### Answers take a while

The first request can take longer while Ollama loads a model into memory.
Ostra allows up to five minutes for local chat inference. Smaller models such as
`qwen3.5:4b` generally respond faster than larger models.

### The app window is blank

Build the frontend from `ostra\frontend` before launching the desktop app:

```powershell
npm install
npm run build
```

### No PDFs are indexed

Confirm that the folder path is correct and contains readable `.pdf` files.
Scanned/image-only PDFs may have no extractable text. Check the message shown
after ingestion for per-file errors.

## Project layout

```text
ostra/
├── backend/          # Offline configuration, PDF ingestion, agents, and API
├── frontend/         # React + TypeScript + Vite UI
├── desktop.py        # pywebview and local API entry point
├── requirements.txt
└── README.md
```

## License

Ostra is distributed under the MIT License. See [LICENSE](LICENSE) for the
full license text. Third-party dependencies are licensed separately; see the
executable distribution note above before redistributing a bundled build.
