import os

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["DO_NOT_TRACK"] = "1"
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

import socket
import threading
import time
import urllib.error
import urllib.request

import uvicorn
import webview

from backend.api import app


class DesktopApi:
    def __init__(self):
        self._window = None

    def select_folder(self) -> str | None:
        if self._window is None:
            return None
        selected = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        return selected[0] if selected else None


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        return int(server.getsockname()[1])


def _wait_for_server(url: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    last_error = "server did not start"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.5) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = str(exc)
            time.sleep(0.2)
    raise RuntimeError(f"Ostra's local API failed to start: {last_error}")


def main() -> None:
    port = _free_local_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="ostra-api", daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    _wait_for_server(f"{url}/api/health")

    bridge = DesktopApi()
    window = webview.create_window(
        "Ostra — Offline Agentic Document Analyzer",
        url,
        js_api=bridge,
        width=1400,
        height=880,
        min_size=(1024, 680),
    )
    bridge._window = window
    webview.start(debug=False)


if __name__ == "__main__":
    main()
