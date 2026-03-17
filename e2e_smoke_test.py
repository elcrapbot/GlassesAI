from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "bridge"))
sys.path.insert(0, str(ROOT / "scanner-api"))

from llm_bridge.scanner_client import bridge_latest_media_to_scanner
from main import ScanHandoffRequest, scan_handoff


def main() -> None:
    fixture_root = Path(tempfile.mkdtemp(prefix="glassesai_media_"))
    files_dir = fixture_root / "files"
    files_dir.mkdir(parents=True, exist_ok=True)

    source_image = Path("/home/daniel/Downloads/IMG_3754.JPG")
    image_name = "20260315_210000_item.jpg"
    (files_dir / image_name).write_bytes(source_image.read_bytes())
    (files_dir / "media.config").write_text(image_name + "\n", encoding="utf-8")

    class ScannerHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/scan-handoff":
                self.send_response(404)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            payload = json.loads(body.decode("utf-8"))
            result = asyncio.run(scan_handoff(ScanHandoffRequest(**payload)))
            data = json.dumps(result).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            del format, args
            return

    media_server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        partial(SimpleHTTPRequestHandler, directory=str(fixture_root)),
    )
    scanner_server = ThreadingHTTPServer(("127.0.0.1", 0), ScannerHandler)
    media_thread = threading.Thread(target=media_server.serve_forever, daemon=True)
    scanner_thread = threading.Thread(target=scanner_server.serve_forever, daemon=True)
    media_thread.start()
    scanner_thread.start()

    try:
        host = f"127.0.0.1:{media_server.server_port}"
        scanner_base = f"http://127.0.0.1:{scanner_server.server_port}"
        download_dir = fixture_root / "downloads"

        result = bridge_latest_media_to_scanner(
            host,
            download_dir=download_dir,
            scanner_base_url=scanner_base,
        )
        print(
            json.dumps(
                {
                    "local_path_exists": Path(result.local_path).is_file(),
                    "selected_filename": result.media_selection.filename,
                    "scanner_delivered": (
                        result.scanner_submission.delivered
                        if result.scanner_submission
                        else None
                    ),
                    "scanner_status": (
                        result.scanner_submission.status_code
                        if result.scanner_submission
                        else None
                    ),
                    "summary_speech": (
                        (result.scanner_submission.response_json or {}).get("summary_speech")
                        if result.scanner_submission
                        else None
                    ),
                },
                indent=2,
            )
        )
    finally:
        media_server.shutdown()
        scanner_server.shutdown()


if __name__ == "__main__":
    main()
