"""Main desktop window for DownMeni."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from downmeni import __app_name__, __version__
from downmeni.config import AppConfig
from downmeni.core.manager import DownloadManager
from downmeni.models import (
    CODEC_LABELS,
    QUALITY_LABELS,
    DownloadTask,
    PlayInfo,
    TaskStatus,
    VideoInfo,
)
from downmeni.ui.login_dialog import LoginDialog
from downmeni.ui.settings_dialog import SettingsDialog
from downmeni.ui.task_widget import TaskCardWidget
from downmeni.utils import format_duration


class MainWindow(QMainWindow):
    """Primary application window."""

    _task_updated_sig = Signal(object)
    _parse_done_sig = Signal(object, object)  # VideoInfo, PlayInfo | None
    _parse_error_sig = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} · 高稳 B 站视频下载器")
        self.resize(980, 680)
        self.setMinimumSize(820, 560)

        self.config = AppConfig.load()
        self.manager = DownloadManager(
            config=self.config,
            on_task_updated=lambda task: self._task_updated_sig.emit(task),
        )

        self._current_video: VideoInfo | None = None
        self._current_play: PlayInfo | None = None
        self._task_cards: dict[str, TaskCardWidget] = {}
        self._current_filter: str = "all"

        self._task_updated_sig.connect(self._on_task_updated)
        self._parse_done_sig.connect(self._on_parse_done)
        self._parse_error_sig.connect(self._on_parse_error)

        self._build_ui()
        self._refresh_account_button()
        self._load_existing_tasks()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header Bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(60)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(20, 0, 20, 0)
        h_layout.setSpacing(12)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(0)
        brand = QLabel(__app_name__)
        brand.setObjectName("BrandTitle")
        sub = QLabel("自研多段 Range + CDN 智能切换 + FFmpeg 无损混流")
        sub.setObjectName("BrandSub")
        brand_box.addWidget(brand)
        brand_box.addWidget(sub)
        h_layout.addLayout(brand_box)

        h_layout.addStretch()

        self.account_btn = QPushButton("未登录 · 点击扫码")
        self.account_btn.clicked.connect(self._open_login)
        h_layout.addWidget(self.account_btn)

        settings_btn = QPushButton("设置")
        settings_btn.clicked.connect(self._open_settings)
        h_layout.addWidget(settings_btn)

        main_layout.addWidget(header)

        # Tabs container
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(20, 12, 20, 16)
        body_layout.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_parse_tab(), "解析下载")
        self.tabs.addTab(self._build_queue_tab(), "下载队列")
        body_layout.addWidget(self.tabs)

        main_layout.addWidget(body, stretch=1)

        # Subtle bottom-right attribution footer
        footer_bar = QHBoxLayout()
        footer_bar.setContentsMargins(20, 0, 20, 8)
        footer_bar.addStretch()
        by_label = QLabel("By Gemini")
        by_label.setStyleSheet("color: #5C667A; font-size: 11px;")
        footer_bar.addWidget(by_label)
        main_layout.addLayout(footer_bar)

    def _build_parse_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(12)

        # Input bar
        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText(
            "粘贴 B 站视频链接、BV/AV 号、b23.tv 短链或番剧 ep/ss 链接..."
        )
        self.url_input.returnPressed.connect(self._on_parse_clicked)
        input_row.addWidget(self.url_input, stretch=1)

        self.parse_btn = QPushButton("解析视频")
        self.parse_btn.setObjectName("PrimaryButton")
        self.parse_btn.setFixedWidth(110)
        self.parse_btn.clicked.connect(self._on_parse_clicked)
        input_row.addWidget(self.parse_btn)
        layout.addLayout(input_row)

        # Video metadata summary card
        self.video_card = QFrame()
        self.video_card.setObjectName("Card")
        vc_layout = QVBoxLayout(self.video_card)
        vc_layout.setContentsMargins(16, 12, 16, 12)
        vc_layout.setSpacing(6)

        self.video_title_label = QLabel("请输入链接并点击「解析视频」")
        self.video_title_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.video_title_label.setWordWrap(True)
        vc_layout.addWidget(self.video_title_label)

        self.video_meta_label = QLabel("支持单P / 多P / 番剧 / 4K / 杜比 / Hi-Res（高画质需扫码登录）")
        self.video_meta_label.setStyleSheet("color: #8A94A6; font-size: 12px;")
        vc_layout.addWidget(self.video_meta_label)
        layout.addWidget(self.video_card)

        # Stream options row
        opt_row = QHBoxLayout()
        opt_row.setSpacing(10)

        opt_row.addWidget(QLabel("画质:"))
        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(160)
        self.quality_combo.addItem("1080P 高清", 80)
        opt_row.addWidget(self.quality_combo)

        opt_row.addWidget(QLabel("编码:"))
        self.codec_combo = QComboBox()
        self.codec_combo.setMinimumWidth(130)
        self.codec_combo.addItem("AVC (H.264)", 7)
        self.codec_combo.addItem("HEVC (H.265)", 12)
        self.codec_combo.addItem("AV1", 13)
        opt_row.addWidget(self.codec_combo)

        self.audio_only_cb = QCheckBox("仅下载音频")
        opt_row.addWidget(self.audio_only_cb)

        opt_row.addStretch()

        sel_all_btn = QPushButton("全选")
        sel_all_btn.clicked.connect(lambda: self._set_all_episodes(True))
        opt_row.addWidget(sel_all_btn)

        sel_none_btn = QPushButton("取消全选")
        sel_none_btn.clicked.connect(lambda: self._set_all_episodes(False))
        opt_row.addWidget(sel_none_btn)

        self.enqueue_btn = QPushButton("添加到下载队列")
        self.enqueue_btn.setObjectName("AccentButton")
        self.enqueue_btn.setEnabled(False)
        self.enqueue_btn.clicked.connect(self._on_enqueue_clicked)
        opt_row.addWidget(self.enqueue_btn)

        layout.addLayout(opt_row)

        # Episode list
        self.episode_list = QListWidget()
        layout.addWidget(self.episode_list, stretch=1)

        return page

    def _build_queue_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(10)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self._filter_buttons: dict[str, QPushButton] = {}
        for key, label in [
            ("all", "全部"),
            ("active", "进行中"),
            ("completed", "已完成"),
            ("failed", "失败/暂停"),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda checked=False, k=key: self._set_filter(k))
            self._filter_buttons[key] = btn
            toolbar.addWidget(btn)

        toolbar.addStretch()

        pause_all_btn = QPushButton("全部暂停")
        pause_all_btn.clicked.connect(self._pause_all)
        toolbar.addWidget(pause_all_btn)

        resume_all_btn = QPushButton("全部继续")
        resume_all_btn.clicked.connect(self._resume_all)
        toolbar.addWidget(resume_all_btn)

        open_dir_btn = QPushButton("打开下载目录")
        open_dir_btn.clicked.connect(self._open_download_dir)
        toolbar.addWidget(open_dir_btn)

        layout.addLayout(toolbar)

        # Scroll area for task cards
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.queue_container = QWidget()
        self.queue_layout = QVBoxLayout(self.queue_container)
        self.queue_layout.setContentsMargins(0, 4, 4, 4)
        self.queue_layout.setSpacing(10)
        self.queue_layout.addStretch()
        scroll.setWidget(self.queue_container)
        layout.addWidget(scroll, stretch=1)

        self._empty_queue_label = QLabel("当前没有下载任务，去「解析下载」页添加视频吧。")
        self._empty_queue_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_queue_label.setStyleSheet("color: #6B7588; padding: 40px;")
        self.queue_layout.insertWidget(0, self._empty_queue_label)

        self._set_filter("all")
        return page

    # ------------------------------------------------------------------
    # Account & Settings
    # ------------------------------------------------------------------

    def _refresh_account_button(self) -> None:
        if self.config.user_name:
            vip = " [大会员]" if self.config.is_vip else ""
            self.account_btn.setText(f"{self.config.user_name}{vip}")
        else:
            self.account_btn.setText("未登录 · 点击扫码")

    def _open_login(self) -> None:
        dlg = LoginDialog(self.manager, self)
        if dlg.exec():
            self._refresh_account_button()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.config, self)
        if dlg.exec():
            self.manager.apply_config(self.config)

    # ------------------------------------------------------------------
    # Parsing & Enqueueing
    # ------------------------------------------------------------------

    def _on_parse_clicked(self) -> None:
        raw = self.url_input.text().strip()
        if not raw:
            return
        self.parse_btn.setEnabled(False)
        self.parse_btn.setText("解析中...")
        self.enqueue_btn.setEnabled(False)
        self.video_title_label.setText("正在解析视频元数据与可用画质...")
        self.video_meta_label.setText("")

        async def _parse():
            info = await self.manager.client.parse_video(raw)
            play: PlayInfo | None = None
            if info.episodes:
                ep0 = info.episodes[0]
                try:
                    play = await self.manager.client.get_play_info(
                        bvid=ep0.bvid or info.bvid,
                        cid=ep0.cid,
                        ep_id=ep0.ep_id,
                        is_bangumi=info.is_bangumi,
                    )
                except Exception:
                    play = None
            return info, play

        fut = self.manager.run_async(_parse())

        def done(f):
            try:
                info, play = f.result()
                self._parse_done_sig.emit(info, play)
            except Exception as exc:
                self._parse_error_sig.emit(str(exc))

        fut.add_done_callback(done)

    def _on_parse_done(self, info: VideoInfo, play: PlayInfo | None) -> None:
        self.parse_btn.setEnabled(True)
        self.parse_btn.setText("解析视频")
        self._current_video = info
        self._current_play = play

        self.video_title_label.setText(info.title)
        kind = "番剧/影视" if info.is_bangumi else f"UP主: {info.owner_name}"
        self.video_meta_label.setText(
            f"{kind}  ·  {info.bvid or f'ss{info.season_id}'}  ·  共 {len(info.episodes)} 个分集"
        )

        # Populate quality & codec dropdowns from actual DASH streams
        self.quality_combo.clear()
        self.codec_combo.clear()
        if play and play.video_streams:
            seen_q: list[int] = []
            seen_c: list[int] = []
            for s in play.video_streams:
                if s.stream_id not in seen_q:
                    seen_q.append(s.stream_id)
                if s.codec_id not in seen_c:
                    seen_c.append(s.codec_id)
            for q in sorted(seen_q, reverse=True):
                self.quality_combo.addItem(QUALITY_LABELS.get(q, f"画质 {q}"), q)
            for c in seen_c:
                self.codec_combo.addItem(CODEC_LABELS.get(c, f"编码 {c}"), c)
        else:
            for q in (120, 116, 112, 80, 64, 32):
                self.quality_combo.addItem(QUALITY_LABELS[q], q)
            for c, label in CODEC_LABELS.items():
                self.codec_combo.addItem(label, c)

        # Populate episodes
        self.episode_list.clear()
        for ep in info.episodes:
            dur = format_duration(ep.duration)
            item = QListWidgetItem(f"P{ep.index:02d}  {ep.title}   [{dur}]")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if len(info.episodes) <= 5 else Qt.CheckState.Unchecked
            )
            item.setData(Qt.ItemDataRole.UserRole, ep)
            self.episode_list.addItem(item)

        self.enqueue_btn.setEnabled(len(info.episodes) > 0)

    def _on_parse_error(self, err: str) -> None:
        self.parse_btn.setEnabled(True)
        self.parse_btn.setText("解析视频")
        self.video_title_label.setText("解析失败")
        self.video_meta_label.setText(err)
        QMessageBox.warning(self, "解析失败", err)

    def _set_all_episodes(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.episode_list.count()):
            self.episode_list.item(i).setCheckState(state)

    def _on_enqueue_clicked(self) -> None:
        if not self._current_video:
            return
        selected = []
        for i in range(self.episode_list.count()):
            item = self.episode_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(item.data(Qt.ItemDataRole.UserRole))

        if not selected:
            QMessageBox.information(self, "提示", "请至少勾选一个要下载的分集")
            return

        qn = int(self.quality_combo.currentData() or 80)
        q_label = self.quality_combo.currentText()
        codec_id = int(self.codec_combo.currentData() or 7)
        audio_only = self.audio_only_cb.isChecked()
        multi = len(self._current_video.episodes) > 1

        for ep in selected:
            title = (
                f"{self._current_video.title} - P{ep.index:02d} {ep.title}"
                if multi
                else self._current_video.title
            )
            task = DownloadTask(
                title=title,
                bvid=ep.bvid or self._current_video.bvid,
                cid=ep.cid,
                ep_id=ep.ep_id,
                is_bangumi=self._current_video.is_bangumi,
                quality_id=qn,
                quality_label=q_label,
                codec_id=codec_id,
                audio_only=audio_only,
                output_dir=self.config.download_dir,
                cover_url=ep.cover_url or self._current_video.cover_url,
            )
            self.manager.add_task(task)

        # Switch to Downloads tab
        self.tabs.setCurrentIndex(1)

    # ------------------------------------------------------------------
    # Queue Management
    # ------------------------------------------------------------------

    def _load_existing_tasks(self) -> None:
        for task in self.manager.list_tasks():
            self._ensure_task_card(task)
        self._apply_filter()

    def _ensure_task_card(self, task: DownloadTask) -> TaskCardWidget:
        card = self._task_cards.get(task.task_id)
        if card is None:
            card = TaskCardWidget(task)
            card.pause_requested.connect(self.manager.pause_task)
            card.resume_requested.connect(self.manager.resume_task)
            card.delete_requested.connect(self._on_delete_task)
            self._task_cards[task.task_id] = card
            self.queue_layout.insertWidget(0, card)
        else:
            card.update_task(task)
        return card

    def _on_task_updated(self, task: DownloadTask) -> None:
        if task.status == TaskStatus.CANCELLED:
            return
        self._ensure_task_card(task)
        self._apply_filter()

    def _on_delete_task(self, task_id: str) -> None:
        self.manager.remove_task(task_id, delete_files=False)
        card = self._task_cards.pop(task_id, None)
        if card is not None:
            self.queue_layout.removeWidget(card)
            card.deleteLater()
        self._apply_filter()

    def _set_filter(self, key: str) -> None:
        self._current_filter = key
        for k, btn in self._filter_buttons.items():
            btn.setObjectName("PrimaryButton" if k == key else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._apply_filter()

    def _apply_filter(self) -> None:
        visible_count = 0
        for task_id, card in self._task_cards.items():
            st = card._task.status
            show = True
            if self._current_filter == "active":
                show = st in (
                    TaskStatus.QUEUED,
                    TaskStatus.PARSING,
                    TaskStatus.DOWNLOADING,
                    TaskStatus.MUXING,
                )
            elif self._current_filter == "completed":
                show = st == TaskStatus.COMPLETED
            elif self._current_filter == "failed":
                show = st in (TaskStatus.FAILED, TaskStatus.PAUSED)
            card.setVisible(show)
            if show:
                visible_count += 1
        self._empty_queue_label.setVisible(visible_count == 0)

    def _pause_all(self) -> None:
        for task in self.manager.list_tasks():
            if task.status in (TaskStatus.DOWNLOADING, TaskStatus.QUEUED, TaskStatus.PARSING):
                self.manager.pause_task(task.task_id)

    def _resume_all(self) -> None:
        for task in self.manager.list_tasks():
            if task.status in (TaskStatus.PAUSED, TaskStatus.FAILED):
                self.manager.resume_task(task.task_id)

    def _open_download_dir(self) -> None:
        d = Path(self.config.download_dir)
        d.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            subprocess.Popen(["explorer", str(d)])

    def closeEvent(self, event) -> None:
        self.manager.shutdown()
        super().closeEvent(event)
