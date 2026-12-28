"""SQLite persistence for download tasks."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from downmeni.config import get_app_data_dir
from downmeni.models import DownloadTask, TaskStatus


class TaskStore:
    """Thread-safe SQLite store for download tasks and history."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or (get_app_data_dir() / "tasks.db")
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    bvid TEXT NOT NULL,
                    cid INTEGER NOT NULL,
                    ep_id INTEGER NOT NULL DEFAULT 0,
                    is_bangumi INTEGER NOT NULL DEFAULT 0,
                    quality_id INTEGER NOT NULL DEFAULT 80,
                    quality_label TEXT NOT NULL DEFAULT '',
                    codec_id INTEGER NOT NULL DEFAULT 7,
                    audio_only INTEGER NOT NULL DEFAULT 0,
                    output_dir TEXT NOT NULL DEFAULT '',
                    output_path TEXT NOT NULL DEFAULT '',
                    cover_url TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress REAL NOT NULL DEFAULT 0.0,
                    downloaded_bytes INTEGER NOT NULL DEFAULT 0,
                    total_bytes INTEGER NOT NULL DEFAULT 0,
                    active_cdn TEXT NOT NULL DEFAULT '',
                    stage_text TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL DEFAULT 0.0,
                    updated_at REAL NOT NULL DEFAULT 0.0
                )
                """
            )

    def upsert(self, task: DownloadTask) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    task_id, title, bvid, cid, ep_id, is_bangumi,
                    quality_id, quality_label, codec_id, audio_only,
                    output_dir, output_path, cover_url, status, progress,
                    downloaded_bytes, total_bytes, active_cdn, stage_text,
                    error_message, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?
                )
                ON CONFLICT(task_id) DO UPDATE SET
                    title=excluded.title,
                    output_dir=excluded.output_dir,
                    output_path=excluded.output_path,
                    status=excluded.status,
                    progress=excluded.progress,
                    downloaded_bytes=excluded.downloaded_bytes,
                    total_bytes=excluded.total_bytes,
                    active_cdn=excluded.active_cdn,
                    stage_text=excluded.stage_text,
                    error_message=excluded.error_message,
                    updated_at=excluded.updated_at
                """,
                (
                    task.task_id,
                    task.title,
                    task.bvid,
                    task.cid,
                    task.ep_id,
                    int(task.is_bangumi),
                    task.quality_id,
                    task.quality_label,
                    task.codec_id,
                    int(task.audio_only),
                    task.output_dir,
                    task.output_path,
                    task.cover_url,
                    task.status.value,
                    task.progress,
                    task.downloaded_bytes,
                    task.total_bytes,
                    task.active_cdn,
                    task.stage_text,
                    task.error_message,
                    task.created_at,
                    task.updated_at,
                ),
            )

    def load_all(self) -> list[DownloadTask]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC"
            ).fetchall()
        tasks: list[DownloadTask] = []
        for row in rows:
            status = TaskStatus(row["status"])
            # Any task that was active when app closed should come back as paused
            if status in (TaskStatus.DOWNLOADING, TaskStatus.PARSING, TaskStatus.MUXING, TaskStatus.QUEUED):
                status = TaskStatus.PAUSED
            tasks.append(
                DownloadTask(
                    task_id=row["task_id"],
                    title=row["title"],
                    bvid=row["bvid"],
                    cid=row["cid"],
                    ep_id=row["ep_id"],
                    is_bangumi=bool(row["is_bangumi"]),
                    quality_id=row["quality_id"],
                    quality_label=row["quality_label"],
                    codec_id=row["codec_id"],
                    audio_only=bool(row["audio_only"]),
                    output_dir=row["output_dir"],
                    output_path=row["output_path"],
                    cover_url=row["cover_url"],
                    status=status,
                    progress=float(row["progress"]),
                    downloaded_bytes=int(row["downloaded_bytes"]),
                    total_bytes=int(row["total_bytes"]),
                    active_cdn=row["active_cdn"],
                    stage_text="已暂停" if status == TaskStatus.PAUSED else row["stage_text"],
                    error_message=row["error_message"],
                    created_at=float(row["created_at"]),
                    updated_at=float(row["updated_at"]),
                )
            )
        return tasks

    def delete(self, task_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM tasks WHERE task_id = ?", (task_id,))
