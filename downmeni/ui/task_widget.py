"""Card widget representing a single download task in the queue."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from downmeni.models import DownloadTask, TaskStatus
from downmeni.utils import format_bytes, format_speed


class TaskCardWidget(QFrame):
    """Displays real-time status, CDN node, progress, speed, and actions for one task."""

    pause_requested = Signal(str)
    resume_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, task: DownloadTask, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.task_id = task.task_id
        self._task = task
        self.setObjectName("TaskCard")
        self._build_ui()
        self.update_task(task)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        # Row 1: Title + badges
        top = QHBoxLayout()
        top.setSpacing(8)
        self.title_label = QLabel()
        self.title_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        top.addWidget(self.title_label, stretch=1)

        self.quality_badge = QLabel()
        self.quality_badge.setObjectName("BadgeQuality")
        top.addWidget(self.quality_badge)

        self.cdn_badge = QLabel()
        self.cdn_badge.setObjectName("BadgeCDN")
        self.cdn_badge.hide()
        top.addWidget(self.cdn_badge)

        root.addLayout(top)

        # Row 2: Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setTextVisible(False)
        root.addWidget(self.progress_bar)

        # Row 3: Stage/size/speed + action buttons
        bottom = QHBoxLayout()
        bottom.setSpacing(8)

        self.info_label = QLabel()
        self.info_label.setStyleSheet("color: #9AA5B8; font-size: 12px;")
        bottom.addWidget(self.info_label, stretch=1)

        self.speed_label = QLabel()
        self.speed_label.setStyleSheet("color: #00AEEC; font-size: 12px; font-weight: 600;")
        bottom.addWidget(self.speed_label)

        self.toggle_btn = QPushButton("暂停")
        self.toggle_btn.setFixedHeight(28)
        self.toggle_btn.clicked.connect(self._on_toggle)
        bottom.addWidget(self.toggle_btn)

        self.open_btn = QPushButton("打开位置")
        self.open_btn.setFixedHeight(28)
        self.open_btn.clicked.connect(self._on_open_folder)
        bottom.addWidget(self.open_btn)

        self.del_btn = QPushButton("删除")
        self.del_btn.setObjectName("DangerButton")
        self.del_btn.setFixedHeight(28)
        self.del_btn.clicked.connect(lambda: self.delete_requested.emit(self.task_id))
        bottom.addWidget(self.del_btn)

        root.addLayout(bottom)

    def update_task(self, task: DownloadTask) -> None:
        self._task = task
        self.title_label.setText(task.title)
        self.quality_badge.setText("仅音频" if task.audio_only else task.quality_label)

        if task.active_cdn and task.status == TaskStatus.DOWNLOADING:
            self.cdn_badge.setText(task.active_cdn)
            self.cdn_badge.show()
        else:
            self.cdn_badge.hide()

        self.progress_bar.setValue(int(task.progress * 10))

        size_info = ""
        if task.total_bytes > 0:
            size_info = f" · {format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_bytes)}"
        pct_str = f"{task.progress:.1f}%"

        if task.status == TaskStatus.FAILED:
            self.info_label.setStyleSheet("color: #FDA4AF; font-size: 12px;")
            self.info_label.setText(task.stage_text or task.error_message)
        elif task.status == TaskStatus.COMPLETED:
            self.info_label.setStyleSheet("color: #6EE7B7; font-size: 12px;")
            self.info_label.setText(f"已完成 · {task.output_path}")
        else:
            self.info_label.setStyleSheet("color: #9AA5B8; font-size: 12px;")
            self.info_label.setText(f"{task.stage_text} ({pct_str}){size_info}")

        if task.status == TaskStatus.DOWNLOADING and task.speed_bps > 0:
            self.speed_label.setText(format_speed(task.speed_bps))
        else:
            self.speed_label.setText("")

        # Update toggle button state
        if task.status in (TaskStatus.DOWNLOADING, TaskStatus.QUEUED, TaskStatus.PARSING):
            self.toggle_btn.setText("暂停")
            self.toggle_btn.setVisible(True)
            self.toggle_btn.setEnabled(True)
        elif task.status in (TaskStatus.PAUSED, TaskStatus.FAILED, TaskStatus.CANCELLED):
            self.toggle_btn.setText("重试" if task.status == TaskStatus.FAILED else "继续")
            self.toggle_btn.setVisible(True)
            self.toggle_btn.setEnabled(True)
        elif task.status == TaskStatus.MUXING:
            self.toggle_btn.setText("混流中")
            self.toggle_btn.setVisible(True)
            self.toggle_btn.setEnabled(False)
        else:
            self.toggle_btn.setVisible(False)

        self.open_btn.setVisible(task.status == TaskStatus.COMPLETED)

    def _on_toggle(self) -> None:
        if self._task.status in (TaskStatus.DOWNLOADING, TaskStatus.QUEUED, TaskStatus.PARSING):
            self.pause_requested.emit(self.task_id)
        else:
            self.resume_requested.emit(self.task_id)

    def _on_open_folder(self) -> None:
        target = Path(self._task.output_path) if self._task.output_path else Path(self._task.output_dir)
        if os.name == "nt":
            if target.is_file():
                subprocess.Popen(["explorer", "/select,", str(target)])
            elif target.exists():
                subprocess.Popen(["explorer", str(target)])
