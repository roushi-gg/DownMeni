"""Route-A in-process async HTTP Range segmented downloader with CDN failover and resume."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from downmeni.api.bili_client import DEFAULT_HEADERS
from downmeni.core.cdn import CDNSelector

ProgressCallback = Callable[[int, int, float, str], None]
UrlRefresher = Callable[[], Awaitable[list[str]]]


class DownloadPaused(Exception):
    """Raised internally when a download task is paused by the user."""


class DownloadCancelled(Exception):
    """Raised internally when a download task is cancelled by the user."""


class DownloadError(RuntimeError):
    """Raised when a file cannot be downloaded after exhausting retries and CDNs."""


@dataclass
class SegmentState:
    index: int
    start: int
    end: int  # inclusive
    downloaded: int = 0

    @property
    def total(self) -> int:
        return self.end - self.start + 1

    @property
    def done(self) -> bool:
        return self.downloaded >= self.total


class SegmentedDownloader:
    """Downloads a single media stream with multi-segment Range requests,
    persistent resume metadata, CDN failover, and expired-URL refresh."""

    CHUNK_SIZE = 64 * 1024  # 64 KB
    MIN_SEGMENT_SIZE = 1024 * 1024  # 1 MB threshold for splitting

    def __init__(
        self,
        cdn_selector: CDNSelector,
        segments: int = 6,
        speed_limit_kbps: int = 0,
        headers: dict[str, str] | None = None,
        cookies: dict[str, str] | None = None,
    ) -> None:
        self.cdn_selector = cdn_selector
        self.segments = max(1, min(16, int(segments)))
        self.speed_limit_kbps = max(0, int(speed_limit_kbps))
        self.headers = dict(DEFAULT_HEADERS)
        if headers:
            self.headers.update(headers)
        self.cookies = dict(cookies or {})

    async def download_file(
        self,
        urls: list[str],
        target_path: Path,
        pause_event: asyncio.Event,
        cancel_event: asyncio.Event,
        on_progress: ProgressCallback | None = None,
        url_refresher: UrlRefresher | None = None,
    ) -> Path:
        """Download stream into target_path (atomically renamed from .part)."""
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path.exists() and target_path.stat().st_size > 0:
            size = target_path.stat().st_size
            if on_progress:
                on_progress(size, size, 0.0, "CACHED")
            return target_path

        part_path = target_path.with_suffix(target_path.suffix + ".part")
        meta_path = target_path.with_suffix(target_path.suffix + ".meta.json")

        ranked_urls = self.cdn_selector.rank_urls(urls)
        if not ranked_urls:
            raise DownloadError("没有可用的流媒体下载地址")

        async with httpx.AsyncClient(
            headers=self.headers,
            cookies=self.cookies,
            timeout=httpx.Timeout(connect=10.0, read=20.0, write=20.0, pool=10.0),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        ) as client:
            total_size, supports_range, active_url = await self._probe_stream(
                client, ranked_urls, url_refresher
            )

            segments = self._load_or_create_segments(
                meta_path, part_path, total_size, supports_range
            )

            # Ensure .part file exists and has proper size for random-access writes
            if not part_path.exists():
                with open(part_path, "wb") as f:
                    if total_size > 0:
                        f.seek(total_size - 1)
                        f.write(b"\x00")

            state_lock = asyncio.Lock()
            url_pool = list(ranked_urls)
            # Put working probed URL first
            if active_url in url_pool:
                url_pool.remove(active_url)
                url_pool.insert(0, active_url)

            active_cdn_label = self.cdn_selector.label_for_url(active_url)
            window_bytes = 0
            window_start = time.monotonic()
            last_report = 0.0
            last_meta_save = time.monotonic()

            # Speed-limit accounting
            limit_bps = self.speed_limit_kbps * 1024 if self.speed_limit_kbps > 0 else 0
            rate_lock = asyncio.Lock()
            rate_window_start = time.monotonic()
            rate_window_bytes = 0

            def save_meta() -> None:
                payload = {
                    "total_size": total_size,
                    "supports_range": supports_range,
                    "segments": [asdict(s) for s in segments],
                }
                meta_path.write_text(json.dumps(payload), encoding="utf-8")

            save_meta()

            async def throttle(nbytes: int) -> None:
                nonlocal rate_window_start, rate_window_bytes
                if limit_bps <= 0:
                    return
                async with rate_lock:
                    rate_window_bytes += nbytes
                    elapsed = time.monotonic() - rate_window_start
                    expected = rate_window_bytes / limit_bps
                    if expected > elapsed:
                        await asyncio.sleep(expected - elapsed)
                    if time.monotonic() - rate_window_start > 2.0:
                        rate_window_start = time.monotonic()
                        rate_window_bytes = 0

            async def report(force: bool = False) -> None:
                nonlocal window_bytes, window_start, last_report, last_meta_save
                now = time.monotonic()
                if not force and (now - last_report) < 0.2:
                    return
                dt = max(now - window_start, 0.05)
                speed = window_bytes / dt
                if dt >= 1.5:
                    window_bytes = 0
                    window_start = now
                downloaded = sum(s.downloaded for s in segments)
                last_report = now
                if now - last_meta_save >= 1.0 or force:
                    save_meta()
                    last_meta_save = now
                if on_progress:
                    on_progress(downloaded, total_size, speed, active_cdn_label)

            async def refresh_urls_if_possible() -> bool:
                nonlocal url_pool
                if url_refresher is None:
                    return False
                try:
                    fresh = await url_refresher()
                    ranked = self.cdn_selector.rank_urls(fresh)
                    if ranked:
                        url_pool = ranked
                        return True
                except Exception:
                    return False
                return False

            async def download_segment(seg: SegmentState) -> None:
                nonlocal window_bytes, active_cdn_label
                if seg.done:
                    return

                url_idx = 0
                refreshed_once = False
                max_attempts = max(6, len(url_pool) * 3)

                for attempt in range(max_attempts):
                    if cancel_event.is_set():
                        raise DownloadCancelled()
                    if pause_event.is_set():
                        save_meta()
                        raise DownloadPaused()

                    current_url = url_pool[url_idx % len(url_pool)]
                    active_cdn_label = self.cdn_selector.label_for_url(current_url)

                    req_headers: dict[str, str] = {}
                    if supports_range and total_size > 0:
                        req_start = seg.start + seg.downloaded
                        if req_start > seg.end:
                            return
                        req_headers["Range"] = f"bytes={req_start}-{seg.end}"

                    try:
                        async with client.stream("GET", current_url, headers=req_headers) as resp:
                            if resp.status_code in (403, 410):
                                self.cdn_selector.record_failure(current_url)
                                if not refreshed_once and await refresh_urls_if_possible():
                                    refreshed_once = True
                                    url_idx = 0
                                    continue
                                url_idx += 1
                                await asyncio.sleep(0.5 * min(attempt + 1, 4))
                                continue

                            if resp.status_code not in (200, 206):
                                self.cdn_selector.record_failure(current_url)
                                url_idx += 1
                                await asyncio.sleep(0.6 * min(attempt + 1, 5))
                                continue

                            # If server ignored Range and returned 200 for a non-zero offset, reset segment
                            if resp.status_code == 200 and seg.downloaded > 0 and seg.index == 0:
                                seg.downloaded = 0

                            write_pos = seg.start + seg.downloaded
                            with open(part_path, "r+b") as fh:
                                fh.seek(write_pos)
                                async for chunk in resp.aiter_bytes(self.CHUNK_SIZE):
                                    if cancel_event.is_set():
                                        raise DownloadCancelled()
                                    if pause_event.is_set():
                                        save_meta()
                                        raise DownloadPaused()
                                    if not chunk:
                                        continue
                                    # Clamp chunk if server sent slightly past segment end
                                    if total_size > 0:
                                        remaining = seg.total - seg.downloaded
                                        if remaining <= 0:
                                            break
                                        if len(chunk) > remaining:
                                            chunk = chunk[:remaining]
                                    fh.write(chunk)
                                    n = len(chunk)
                                    seg.downloaded += n
                                    async with state_lock:
                                        window_bytes += n
                                    await throttle(n)
                                    await report()

                            if total_size == 0 or seg.done:
                                self.cdn_selector.record_success(current_url)
                                return

                            # Incomplete read (CDN dropped connection mid-stream): rotate CDN and continue from exact offset
                            self.cdn_selector.record_failure(current_url)
                            url_idx += 1
                            await asyncio.sleep(0.4)

                    except (DownloadPaused, DownloadCancelled):
                        raise
                    except (httpx.HTTPError, OSError, asyncio.TimeoutError):
                        self.cdn_selector.record_failure(current_url)
                        url_idx += 1
                        await asyncio.sleep(min(0.6 * (attempt + 1), 4.0))

                raise DownloadError(f"分片 #{seg.index} 下载失败，已尝试所有 CDN 节点")

            tasks = [asyncio.create_task(download_segment(seg)) for seg in segments]
            try:
                await asyncio.gather(*tasks)
            except BaseException:
                for t in tasks:
                    if not t.done():
                        t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                save_meta()
                raise

            await report(force=True)

        # Verify integrity and finalize
        if total_size > 0 and part_path.stat().st_size != total_size:
            raise DownloadError(
                f"文件大小校验不匹配: 实际 {part_path.stat().st_size} != 预期 {total_size}"
            )
        part_path.replace(target_path)
        meta_path.unlink(missing_ok=True)
        return target_path

    async def _probe_stream(
        self,
        client: httpx.AsyncClient,
        urls: list[str],
        url_refresher: UrlRefresher | None,
    ) -> tuple[int, bool, str]:
        """Probe total file size and Range support using bytes=0-0 GET."""
        candidates = list(urls)
        refreshed = False

        for _ in range(2):
            for url in candidates:
                try:
                    async with client.stream(
                        "GET", url, headers={"Range": "bytes=0-0"}
                    ) as resp:
                        if resp.status_code == 206:
                            content_range = resp.headers.get("Content-Range", "")
                            if "/" in content_range:
                                total_str = content_range.rsplit("/", 1)[-1].strip()
                                if total_str.isdigit():
                                    self.cdn_selector.record_success(url)
                                    return int(total_str), True, url
                        elif resp.status_code == 200:
                            cl = resp.headers.get("Content-Length", "")
                            total = int(cl) if cl.isdigit() else 0
                            self.cdn_selector.record_success(url)
                            return total, False, url
                        else:
                            self.cdn_selector.record_failure(url)
                except (httpx.HTTPError, OSError):
                    self.cdn_selector.record_failure(url)

            if not refreshed and url_refresher is not None:
                refreshed = True
                try:
                    fresh = await url_refresher()
                    if fresh:
                        candidates = self.cdn_selector.rank_urls(fresh)
                        continue
                except Exception:
                    pass
            break

        raise DownloadError("所有 CDN 节点均无法连接或已失效")

    def _load_or_create_segments(
        self,
        meta_path: Path,
        part_path: Path,
        total_size: int,
        supports_range: bool,
    ) -> list[SegmentState]:
        if meta_path.exists() and part_path.exists():
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                if (
                    data.get("total_size") == total_size
                    and data.get("supports_range") == supports_range
                    and isinstance(data.get("segments"), list)
                ):
                    return [SegmentState(**s) for s in data["segments"]]
            except Exception:
                pass

        if not supports_range or total_size <= self.MIN_SEGMENT_SIZE:
            end = max(0, total_size - 1)
            return [SegmentState(index=0, start=0, end=end, downloaded=0)]

        count = min(self.segments, max(1, total_size // self.MIN_SEGMENT_SIZE))
        chunk = total_size // count
        segs: list[SegmentState] = []
        for i in range(count):
            start = i * chunk
            end = (total_size - 1) if i == count - 1 else (start + chunk - 1)
            segs.append(SegmentState(index=i, start=start, end=end, downloaded=0))
        return segs
