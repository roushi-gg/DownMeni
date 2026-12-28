"""Settings dialog for configuring download paths, concurrency, CDN, and FFmpeg."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from downmeni.config import AppConfig


class SettingsDialog(QDialog):
    """Application settings dialog."""

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("设置 - DownMeni")
        self.setMinimumWidth(520)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(12)

        # Download directory
        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(self.config.download_dir)
        browse_dir = QPushButton("选择目录")
        browse_dir.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.dir_edit)
        dir_row.addWidget(browse_dir)
        form.addRow("下载目录:", dir_row)

        # FFmpeg path
        ff_row = QHBoxLayout()
        self.ffmpeg_edit = QLineEdit(self.config.ffmpeg_path)
        browse_ff = QPushButton("浏览")
        browse_ff.clicked.connect(self._browse_ffmpeg)
        ff_row.addWidget(self.ffmpeg_edit)
        ff_row.addWidget(browse_ff)
        form.addRow("FFmpeg 路径:", ff_row)

        # Concurrent tasks
        self.concurrent_spin = QSpinBox()
        self.concurrent_spin.setRange(1, 6)
        self.concurrent_spin.setValue(self.config.max_concurrent_tasks)
        form.addRow("同时下载任务数:", self.concurrent_spin)

        # Segments per file
        self.segments_spin = QSpinBox()
        self.segments_spin.setRange(1, 16)
        self.segments_spin.setValue(self.config.segments_per_file)
        form.addRow("单文件分片线程数:", self.segments_spin)

        # Speed limit
        self.speed_spin = QSpinBox()
        self.speed_spin.setRange(0, 200000)
        self.speed_spin.setSingleStep(512)
        self.speed_spin.setSuffix(" KB/s (0 = 不限速)")
        self.speed_spin.setValue(self.config.speed_limit_kbps)
        form.addRow("单任务限速:", self.speed_spin)

        # Output format
        self.format_combo = QComboBox()
        self.format_combo.addItems(["mp4", "mkv"])
        self.format_combo.setCurrentText(self.config.output_format)
        form.addRow("默认封装格式:", self.format_combo)

        root.addLayout(form)

        # Checkboxes
        self.official_cdn_cb = QCheckBox("优先选择 B 站官方 UPOS 镜像节点（推荐）")
        self.official_cdn_cb.setChecked(self.config.prefer_official_cdn)
        root.addWidget(self.official_cdn_cb)

        self.avoid_pcdn_cb = QCheckBox("自动降级 / 避开不稳定的 PCDN / MCDN 节点（推荐）")
        self.avoid_pcdn_cb.setChecked(self.config.avoid_pcdn)
        root.addWidget(self.avoid_pcdn_cb)

        self.cover_cb = QCheckBox("同时保存视频封面 (.jpg)")
        self.cover_cb.setChecked(self.config.download_cover)
        root.addWidget(self.cover_cb)

        self.danmaku_cb = QCheckBox("同时保存弹幕文件 (.xml)")
        self.danmaku_cb.setChecked(self.config.download_danmaku)
        root.addWidget(self.danmaku_cb)

        # Footer
        footer = QHBoxLayout()
        footer.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("保存设置")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save)
        footer.addWidget(cancel_btn)
        footer.addWidget(save_btn)
        root.addLayout(footer)

    def _browse_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择下载目录", self.dir_edit.text())
        if folder:
            self.dir_edit.setText(folder)

    def _browse_ffmpeg(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择 ffmpeg 可执行文件", self.ffmpeg_edit.text(), "Executable (*.exe);;All (*.*)"
        )
        if file_path:
            self.ffmpeg_edit.setText(file_path)

    def _save(self) -> None:
        self.config.download_dir = self.dir_edit.text().strip() or self.config.download_dir
        self.config.ffmpeg_path = self.ffmpeg_edit.text().strip() or "ffmpeg"
        self.config.max_concurrent_tasks = self.concurrent_spin.value()
        self.config.segments_per_file = self.segments_spin.value()
        self.config.speed_limit_kbps = self.speed_spin.value()
        self.config.output_format = self.format_combo.currentText()
        self.config.prefer_official_cdn = self.official_cdn_cb.isChecked()
        self.config.avoid_pcdn = self.avoid_pcdn_cb.isChecked()
        self.config.download_cover = self.cover_cb.isChecked()
        self.config.download_danmaku = self.danmaku_cb.isChecked()
        self.config.save()
        self.accept()
