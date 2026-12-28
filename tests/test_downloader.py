"""Integration tests for SegmentedDownloader (Range download, pause/resume, CDN failover)."""

from __future__ import annotations

import asyncio
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from downmeni.core.cdn import CDNSelector
from downmeni.core.downloader import DownloadPaused, SegmentedDownloader


def _start_range_server(payload: bytes, fail_first_n: int = 0):
    state = {"hits": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            state["hits"] += 1
            if self.path == "/fail":
                self.send_response(503)
                self.end_headers()
                return
            if self.path == "/expired":
                self.send_response(403)
                self.end_headers()
                return
            if self.path == "/flaky" and state["hits"] <= fail_first_n:
                self.send_response(500)
                self.end_headers()
                return

            rng = self.headers.get("Range")
            total = len(payload)
            if rng and rng.startswith("bytes="):
                spec = rng[6:]
                start_s, end_s = spec.split("-", 1)
                start = int(start_s)
                end = int(end_s) if end_s else total - 1
                end = min(end, total - 1)
                chunk = payload[start : end + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                self.wfile.write(chunk)
            else:
                self.send_response(200)
                self.send_header("Content-Length", str(total))
                self.end_headers()
                self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def test_segmented_download_with_cdn_failover_and_refresh(tmp_path: Path):
    # 3.2 MB deterministic payload (triggers multi-segment splitting)
    payload = (b"DownMeni-RouteA-TestChunk-0123456789ABCDEF" * 80000)
    expected_md5 = hashlib.md5(payload).hexdigest()

    server, port = _start_range_server(payload)
    try:
        good_url = f"http://127.0.0.1:{port}/good"
        bad_url = f"http://127.0.0.1:{port}/fail"
        expired_url = f"http://127.0.0.1:{port}/expired"

        async def run():
            cdn = CDNSelector()
            dl = SegmentedDownloader(cdn_selector=cdn, segments=4)
            target = tmp_path / "video.m4s"

            # First URL fails (503), second is expired (403), refresher supplies good_url
            async def refresh():
                return [good_url]

            out = await dl.download_file(
                urls=[bad_url, expired_url],
                target_path=target,
                pause_event=asyncio.Event(),
                cancel_event=asyncio.Event(),
                url_refresher=refresh,
            )
            assert out.exists()
            assert hashlib.md5(out.read_bytes()).hexdigest() == expected_md5

        asyncio.run(run())
    finally:
        server.shutdown()
        server.server_close()


def test_segmented_download_pause_and_resume(tmp_path: Path):
    payload = bytes(range(256)) * 10000  # 2.56 MB
    expected_md5 = hashlib.md5(payload).hexdigest()
    server, port = _start_range_server(payload)
    try:
        url = f"http://127.0.0.1:{port}/good"

        async def run():
            cdn = CDNSelector()
            dl = SegmentedDownloader(cdn_selector=cdn, segments=2)
            target = tmp_path / "resume_test.m4s"

            pause_evt = asyncio.Event()
            cancel_evt = asyncio.Event()

            def on_prog(downloaded: int, total: int, speed: float, cdn_label: str):
                if downloaded > 0:
                    pause_evt.set()

            paused = False
            try:
                await dl.download_file(
                    urls=[url],
                    target_path=target,
                    pause_event=pause_evt,
                    cancel_event=cancel_evt,
                    on_progress=on_prog,
                )
            except DownloadPaused:
                paused = True

            # Either paused mid-flight or finished before first callback; if paused, resume!
            if paused:
                assert target.with_suffix(".m4s.part").exists()
                assert target.with_suffix(".m4s.meta.json").exists()
                out = await dl.download_file(
                    urls=[url],
                    target_path=target,
                    pause_event=asyncio.Event(),
                    cancel_event=asyncio.Event(),
                )
            else:
                out = target

            assert out.exists()
            assert hashlib.md5(out.read_bytes()).hexdigest() == expected_md5

        asyncio.run(run())
    finally:
        server.shutdown()
        server.server_close()
