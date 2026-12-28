"""QR code and Cookie login dialog for Bilibili authentication."""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

import qrcode
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from downmeni.core.manager import DownloadManager


class LoginDialog(QDialog):
    """Provides Bilibili QR code scanning and manual Cookie import."""

    _qr_loaded = Signal(str, str)
    _qr_error = Signal(str)
    _poll_result = Signal(int, str, dict)
    _account_verified = Signal(dict)
    _account_verify_error = Signal(str)

    def __init__(self, manager: DownloadManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("登录 B 站账号")
        self.setMinimumSize(400, 440)
        self._qrcode_key = ""
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(2000)
        self._poll_timer.timeout.connect(self._do_poll)

        self._qr_loaded.connect(self._on_qr_loaded)
        self._qr_error.connect(self._on_qr_error)
        self._poll_result.connect(self._on_poll_result)
        self._account_verified.connect(self._on_account_verified)
        self._account_verify_error.connect(self._on_account_verify_error)

        self._build_ui()
        self._request_qrcode()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        tabs = QTabWidget()
        root.addWidget(tabs)

        # Tab 1: QR code
        qr_tab = QWidget()
        qr_layout = QVBoxLayout(qr_tab)
        qr_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_layout.setSpacing(12)

        self.qr_label = QLabel("正在加载二维码...")
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setFixedSize(220, 220)
        self.qr_label.setStyleSheet(
            "background-color: #FFFFFF; color: #222; border-radius: 10px; padding: 8px;"
        )
        qr_layout.addWidget(self.qr_label, alignment=Qt.AlignmentFlag.AlignCenter)

        self.status_label = QLabel("请使用哔哩哔哩手机 App 扫码登录")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setStyleSheet("color: #9AA5B8;")
        qr_layout.addWidget(self.status_label)

        self.refresh_btn = QPushButton("刷新二维码")
        self.refresh_btn.clicked.connect(self._request_qrcode)
        qr_layout.addWidget(self.refresh_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        tabs.addTab(qr_tab, "扫码登录")

        # Tab 2: Manual Cookie
        cookie_tab = QWidget()
        c_layout = QVBoxLayout(cookie_tab)
        c_layout.setSpacing(10)

        tip = QLabel(
            "粘贴浏览器中的 Cookie 字符串（至少包含 SESSDATA），例如：\n"
            "SESSDATA=xxx; bili_jct=yyy; DedeUserID=123"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #9AA5B8;")
        c_layout.addWidget(tip)

        self.cookie_edit = QPlainTextEdit()
        self.cookie_edit.setPlaceholderText("在此粘贴 Cookie 字符串...")
        c_layout.addWidget(self.cookie_edit)

        import_btn = QPushButton("验证并保存 Cookie")
        import_btn.setObjectName("PrimaryButton")
        import_btn.clicked.connect(self._import_cookie)
        c_layout.addWidget(import_btn)

        tabs.addTab(cookie_tab, "Cookie 导入")

        # Footer buttons
        footer = QHBoxLayout()
        if self.manager.config.cookies:
            logout_btn = QPushButton("退出当前账号")
            logout_btn.setObjectName("DangerButton")
            logout_btn.clicked.connect(self._logout)
            footer.addWidget(logout_btn)
        footer.addStretch()
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _request_qrcode(self) -> None:
        self._poll_timer.stop()
        self.status_label.setText("正在获取二维码...")
        fut = self.manager.run_async(self.manager.client.get_login_qrcode())

        def done(f):
            try:
                url, key = f.result()
                self._qr_loaded.emit(url, key)
            except Exception as exc:
                self._qr_error.emit(str(exc))

        fut.add_done_callback(done)

    def _on_qr_loaded(self, url: str, key: str) -> None:
        self._qrcode_key = key
        qr = qrcode.QRCode(box_size=6, border=2)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        qimg = QImage.fromData(buf.getvalue(), "PNG")
        pix = QPixmap.fromImage(qimg).scaled(
            204,
            204,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.qr_label.setPixmap(pix)
        self.status_label.setText("请使用哔哩哔哩 App 扫码登录")
        self._poll_timer.start()

    def _on_qr_error(self, err: str) -> None:
        self.status_label.setText(f"获取二维码失败: {err}")

    def _do_poll(self) -> None:
        if not self._qrcode_key:
            return
        fut = self.manager.run_async(
            self.manager.client.poll_login_qrcode(self._qrcode_key)
        )

        def done(f):
            try:
                code, msg, cookies = f.result()
                self._poll_result.emit(code, msg, cookies)
            except Exception:
                pass

        fut.add_done_callback(done)

    def _on_poll_result(self, code: int, msg: str, cookies: dict) -> None:
        if code == 86101:
            self.status_label.setText("等待扫码...")
        elif code == 86090:
            self.status_label.setText("已扫码，请在手机端点击确认登录")
        elif code == 86038:
            self._poll_timer.stop()
            self.status_label.setText("二维码已过期，请点击「刷新二维码」")
        elif code == 0:
            self._poll_timer.stop()
            self.status_label.setText("扫码成功，正在获取账号信息...")
            self._save_and_verify(cookies)

    def _import_cookie(self) -> None:
        raw = self.cookie_edit.toPlainText().strip()
        if not raw:
            QMessageBox.warning(self, "提示", "请先粘贴 Cookie 内容")
            return
        cookies: dict[str, str] = {}
        for part in raw.split(";"):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                cookies[k.strip()] = v.strip()
        if "SESSDATA" not in cookies:
            QMessageBox.warning(self, "提示", "Cookie 中未找到 SESSDATA 字段")
            return
        self._save_and_verify(cookies)

    def _save_and_verify(self, cookies: dict[str, str]) -> None:
        self.manager.client.set_cookies(cookies)
        fut = self.manager.run_async(self.manager.client.get_nav_info())

        def done(f):
            try:
                nav = f.result()
                self._account_verified.emit({"nav": nav, "cookies": cookies})
            except Exception as exc:
                self._account_verify_error.emit(str(exc))

        fut.add_done_callback(done)

    def _on_account_verified(self, payload: dict) -> None:
        nav = payload["nav"]
        cookies = payload["cookies"]
        if not nav.get("isLogin"):
            QMessageBox.warning(self, "登录失败", "Cookie 无效或已过期，请重试")
            return
        cfg = self.manager.config
        cfg.cookies = cookies
        cfg.user_name = nav.get("uname", "")
        cfg.user_mid = int(nav.get("mid", 0))
        cfg.is_vip = int(nav.get("vipStatus", 0)) == 1
        cfg.save()
        self.manager.apply_config(cfg)
        self.accept()

    def _on_account_verify_error(self, err: str) -> None:
        QMessageBox.warning(self, "验证失败", f"无法验证账号信息：{err}")

    def _logout(self) -> None:
        cfg = self.manager.config
        cfg.cookies = {}
        cfg.user_name = ""
        cfg.user_mid = 0
        cfg.is_vip = False
        cfg.save()
        self.manager.apply_config(cfg)
        self.accept()

    def closeEvent(self, event) -> None:
        self._poll_timer.stop()
        super().closeEvent(event)
