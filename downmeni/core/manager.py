"""DownloadManager orchestrating concurrent tasks on a background asyncio loop."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from pathlib import Path

from downmeni.api.bili_client import BiliClient
from downmeni.config import AppConfig
from downmeni.core.cdn import CDNSelector
from downmeni.core.downloader import (
    DownloadCancelled,
    DownloadPaused,
    SegmentedDownloader,
)
from downmeni.core.muxer import mux_video_audio
from downmeni.core.store import TaskStore
from downmeni.models import DownloadTask, PlayInfo, StreamInfo, TaskStatus, VideoInfo
from downmeni.utils import sanitize_filename

TaskUpdateCallback = Callable[[DownloadTask], None]


class _TaskControl:
    def __init__(self) -> None:
        self.pause_event = asyncio.Event()
        self.cancel_event = asyncio.Event()


class DownloadManager:
    """Runs an isolated asyncio loop in a daemon thread to serve the Qt GUI."""

    def __init__(
        self,
        config: AppConfig,
        store: TaskStore | None = None,
        on_task_updated: TaskUpdateCallback | None = None,
    ) -> None:
        self.config = config
        self.store = store or TaskStore()
        self.on_task_updated = on_task_updated

        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="DownMeniEngine", daemon=True)
        self._thread.start()

        self._client = BiliClient(
            cookies=config.cookies,
            min_interval=config.api_min_interval_sec,
        )
        self._cdn = CDNSelector(
            prefer_official=config.prefer_official_cdn,
            avoid_pcdn=config.avoid_pcdn,
        )

        self._tasks: dict[str, DownloadTask] = {}
        self._controls: dict[str, _TaskControl] = {}
        self._running_futures: dict[str, asyncio.Future] = {}
        self._semaphore: asyncio.Semaphore | None = None

        # Restore saved tasks from SQLite
        for t in self.store.load_all():
            self._tasks[t.task_id] = t

        self._submit_coro(self._init_async())

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    async def _init_async(self) -> None:
        self._semaphore = asyncio.Semaphore(max(1, self.config.max_concurrent_tasks))

    def _submit_coro(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def shutdown(self) -> None:
        for ctrl in self._controls.values():
            ctrl.pause_event.set()
        try:
            fut = self._submit_coro(self._client.close())
            fut.result(timeout=3.0)
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=2.0)

    # ------------------------------------------------------------------
    # Config & Auth Helpers (safe to call from GUI thread via futures)
    # ------------------------------------------------------------------

    def apply_config(self, config: AppConfig) -> None:
        self.config = config
        self._cdn.prefer_official = config.prefer_official_cdn
        self._cdn.avoid_pcdn = config.avoid_pcdn
        self._client.set_cookies(config.cookies)
        self._submit_coro(self._update_semaphore(config.max_concurrent_tasks))

    async def _update_semaphore(self, limit: int) -> None:
        self._semaphore = asyncio.Semaphore(max(1, limit))

    def run_async(self, coro):
        """Schedule an async coroutine on the engine loop and return concurrent.futures.Future."""
        return self._submit_coro(coro)

    @property
    def client(self) -> BiliClient:
        return self._client

    def list_tasks(self) -> list[DownloadTask]:
        return sorted(self._tasks.values(), key=lambda t: t.created_at, reverse=True)

    # ------------------------------------------------------------------
    # Task Lifecycle
    # ------------------------------------------------------------------

    def add_task(self, task: DownloadTask) -> DownloadTask:
        if not task.output_dir:
            task.output_dir = self.config.download_dir
        task.status = TaskStatus.QUEUED
        task.stage_text = "等待队列"
        task.updated_at = time.time()
        self._tasks[task.task_id] = task
        self.store.upsert(task)
        self._emit(task)
        self._start_task(task.task_id)
        return task

    def pause_task(self, task_id: str) -> None:
        ctrl = self._controls.get(task_id)
        if ctrl:
            self._loop.call_soon_threadsafe(ctrl.pause_event.set)
        task = self._tasks.get(task_id)
        if task and task.status == TaskStatus.QUEUED:
            task.status = TaskStatus.PAUSED
            task.stage_text = "已暂停"
            task.speed_bps = 0.0
            self._save_and_emit(task)

    def resume_task(self, task_id: str) -> None:
        task = self._tasks.get(task_id)
        if not task:
            return
        if task.status in (TaskStatus.PAUSED, TaskStatus.FAILED, TaskStatus.CANCELLED):
            task.status = TaskStatus.QUEUED
            task.error_message = ""
            task.stage_text = "等待恢复"
            self._save_and_emit(task)
            self._start_task(task_id)

    def remove_task(self, task_id: str, delete_files: bool = False) -> None:
        ctrl = self._controls.get(task_id)
        if ctrl:
            self._loop.call_soon_threadsafe(ctrl.cancel_event.set)
        task = self._tasks.pop(task_id, None)
        self.store.delete(task_id)
        if delete_files and task:
            self._cleanup_temp_files(task)
            if task.output_path:
                Path(task.output_path).unlink(missing_ok=True)

    def _start_task(self, task_id: str) -> None:
        ctrl = _TaskControl()
        self._controls[task_id] = ctrl
        fut = self._submit_coro(self._execute_task(task_id, ctrl))
        self._running_futures[task_id] = fut

    def _save_and_emit(self, task: DownloadTask) -> None:
        task.updated_at = time.time()
        if task.task_id in self._tasks:
            self.store.upsert(task)
        self._emit(task)

    def _emit(self, task: DownloadTask) -> None:
        if self.on_task_updated:
            try:
                self.on_task_updated(task)
            except Exception:
                pass

    def _temp_dir_for(self, task: DownloadTask) -> Path:
        d = Path(task.output_dir) / ".downmeni_tmp" / task.task_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _cleanup_temp_files(self, task: DownloadTask) -> None:
        tmp_dir = Path(task.output_dir) / ".downmeni_tmp" / task.task_id
        if tmp_dir.exists():
            for child in tmp_dir.iterdir():
                child.unlink(missing_ok=True)
            try:
                tmp_dir.rmdir()
            except OSError:
                pass

    @staticmethod
    def _pick_stream(
        streams: list[StreamInfo],
        preferred_id: int,
        preferred_codec: int,
    ) -> StreamInfo | None:
        if not streams:
            return None
        # 1. Exact quality + codec match
        for s in streams:
            if s.stream_id == preferred_id and s.codec_id == preferred_codec:
                return s
        # 2. Exact quality match (any codec)
        for s in streams:
            if s.stream_id == preferred_id:
                return s
        # 3. Highest quality <= preferred_id with preferred codec
        lower = [s for s in streams if s.stream_id <= preferred_id]
        for s in lower:
            if s.codec_id == preferred_codec:
                return s
        if lower:
            return lower[0]
        return streams[0]

    async def _execute_task(self, task_id: str, ctrl: _TaskControl) -> None:
        task = self._tasks.get(task_id)
        if not task:
            return

        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(max(1, self.config.max_concurrent_tasks))

        async with self._semaphore:
            if ctrl.cancel_event.is_set():
                return
            if ctrl.pause_event.is_set():
                task.status = TaskStatus.PAUSED
                task.stage_text = "已暂停"
                task.speed_bps = 0.0
                self._save_and_emit(task)
                return

            try:
                task.status = TaskStatus.PARSING
                task.stage_text = "正在获取流地址..."
                task.error_message = ""
                self._save_and_emit(task)

                play_info: PlayInfo = await self._client.get_play_info(
                    bvid=task.bvid,
                    cid=task.cid,
                    ep_id=task.ep_id,
                    is_bangumi=task.is_bangumi,
                    qn=task.quality_id,
                )

                video_stream = None
                if not task.audio_only:
                    video_stream = self._pick_stream(
                        play_info.video_streams, task.quality_id, task.codec_id
                    )
                    if video_stream is None:
                        raise RuntimeError("未找到可用的视频流（可能需要登录或大会员权限）")
                    task.quality_label = video_stream.label

                audio_stream = play_info.audio_streams[0] if play_info.audio_streams else None
                if task.audio_only and audio_stream is None:
                    raise RuntimeError("未找到可用的音频流")

                downloader = SegmentedDownloader(
                    cdn_selector=self._cdn,
                    segments=self.config.segments_per_file,
                    speed_limit_kbps=self.config.speed_limit_kbps,
                    cookies=self._client.get_cookies(),
                )

                tmp_dir = self._temp_dir_for(task)
                video_file = tmp_dir / "video.m4s"
                audio_file = tmp_dir / "audio.m4s"

                task.status = TaskStatus.DOWNLOADING
                self._save_and_emit(task)

                async def refresh_video_urls() -> list[str]:
                    fresh = await self._client.get_play_info(
                        bvid=task.bvid,
                        cid=task.cid,
                        ep_id=task.ep_id,
                        is_bangumi=task.is_bangumi,
                        qn=task.quality_id,
                    )
                    picked = self._pick_stream(
                        fresh.video_streams, task.quality_id, task.codec_id
                    )
                    return picked.urls if picked else []

                async def refresh_audio_urls() -> list[str]:
                    fresh = await self._client.get_play_info(
                        bvid=task.bvid,
                        cid=task.cid,
                        ep_id=task.ep_id,
                        is_bangumi=task.is_bangumi,
                        qn=task.quality_id,
                    )
                    return fresh.audio_streams[0].urls if fresh.audio_streams else []

                # Progress weighting: video 85%, audio 15% (or 100% if audio-only)
                if video_stream is not None:
                    def on_v_prog(dl: int, total: int, speed: float, cdn: str) -> None:
                        pct = (dl / total * 85.0) if total > 0 else 0.0
                        task.progress = min(85.0, pct)
                        task.downloaded_bytes = dl
                        task.total_bytes = total
                        task.speed_bps = speed
                        task.active_cdn = cdn
                        task.stage_text = f"下载视频流 ({cdn})"
                        self._emit(task)

                    await downloader.download_file(
                        urls=video_stream.urls,
                        target_path=video_file,
                        pause_event=ctrl.pause_event,
                        cancel_event=ctrl.cancel_event,
                        on_progress=on_v_prog,
                        url_refresher=refresh_video_urls,
                    )

                if audio_stream is not None:
                    base_pct = 85.0 if video_stream is not None else 0.0
                    weight = 15.0 if video_stream is not None else 100.0

                    def on_a_prog(dl: int, total: int, speed: float, cdn: str) -> None:
                        pct = base_pct + ((dl / total * weight) if total > 0 else 0.0)
                        task.progress = min(99.0, pct)
                        task.downloaded_bytes = dl
                        task.total_bytes = total
                        task.speed_bps = speed
                        task.active_cdn = cdn
                        task.stage_text = f"下载音频流 ({cdn})"
                        self._emit(task)

                    await downloader.download_file(
                        urls=audio_stream.urls,
                        target_path=audio_file,
                        pause_event=ctrl.pause_event,
                        cancel_event=ctrl.cancel_event,
                        on_progress=on_a_prog,
                        url_refresher=refresh_audio_urls,
                    )

                # Muxing stage
                task.status = TaskStatus.MUXING
                task.speed_bps = 0.0
                task.progress = 99.0
                task.stage_text = "正在无损混流 (FFmpeg)..."
                self._save_and_emit(task)

                safe_name = sanitize_filename(task.title)
                out_dir = Path(task.output_dir)
                out_dir.mkdir(parents=True, exist_ok=True)

                if task.audio_only:
                    ext = ".flac" if (audio_stream and audio_stream.stream_id == 30251) else ".m4a"
                    out_path = out_dir / f"{safe_name}{ext}"
                    await mux_video_audio(
                        self.config.ffmpeg_path,
                        audio_file,
                        None,
                        out_path,
                    )
                else:
                    ext = ".mkv" if self.config.output_format == "mkv" else ".mp4"
                    out_path = out_dir / f"{safe_name}{ext}"
                    await mux_video_audio(
                        self.config.ffmpeg_path,
                        video_file,
                        audio_file if audio_stream is not None else None,
                        out_path,
                    )

                # Optional cover / danmaku
                if self.config.download_cover and task.cover_url:
                    try:
                        await self._client.download_auxiliary_file(
                            task.cover_url, str(out_dir / f"{safe_name}.jpg")
                        )
                    except Exception:
                        pass
                if self.config.download_danmaku and task.cid:
                    try:
                        await self._client.download_auxiliary_file(
                            f"https://comment.bilibili.com/{task.cid}.xml",
                            str(out_dir / f"{safe_name}.xml"),
                        )
                    except Exception:
                        pass

                self._cleanup_temp_files(task)
                task.output_path = str(out_path)
                task.status = TaskStatus.COMPLETED
                task.progress = 100.0
                task.speed_bps = 0.0
                task.stage_text = "下载完成"
                self._save_and_emit(task)

            except DownloadPaused:
                task.status = TaskStatus.PAUSED
                task.speed_bps = 0.0
                task.stage_text = "已暂停"
                self._save_and_emit(task)
            except DownloadCancelled:
                task.status = TaskStatus.CANCELLED
                task.speed_bps = 0.0
                task.stage_text = "已取消"
                self._cleanup_temp_files(task)
            except Exception as exc:
                task.status = TaskStatus.FAILED
                task.speed_bps = 0.0
                task.error_message = str(exc)
                task.stage_text = f"失败: {exc}"
                self._save_and_emit(task)
            finally:
                self._controls.pop(task_id, None)
                self._running_futures.pop(task_id, None)
