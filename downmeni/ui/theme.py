"""Modern dark QSS theme for DownMeni."""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #12151C;
    color: #E6EAF2;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #E6EAF2;
}

QFrame#HeaderBar {
    background-color: #181C26;
    border-bottom: 1px solid #262C3A;
}

QLabel#BrandTitle {
    font-size: 18px;
    font-weight: 700;
    color: #FB7299;
}

QLabel#BrandSub {
    font-size: 11px;
    color: #8A94A6;
}

QFrame#Card, QFrame#TaskCard {
    background-color: #1A1F2B;
    border: 1px solid #283042;
    border-radius: 10px;
}

QFrame#TaskCard:hover {
    border: 1px solid #3A4660;
}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background-color: #11151E;
    border: 1px solid #2D3648;
    border-radius: 7px;
    padding: 7px 10px;
    color: #F0F3F8;
    selection-background-color: #FB7299;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #FB7299;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #1A1F2B;
    border: 1px solid #2D3648;
    selection-background-color: #FB7299;
    color: #F0F3F8;
}

QPushButton {
    background-color: #252C3D;
    border: 1px solid #333D54;
    border-radius: 7px;
    padding: 7px 14px;
    color: #E6EAF2;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2E374C;
    border-color: #465474;
}

QPushButton:pressed {
    background-color: #1F2533;
}

QPushButton:disabled {
    background-color: #1B202C;
    color: #5C6578;
    border-color: #242A38;
}

QPushButton#PrimaryButton {
    background-color: #FB7299;
    border: none;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover {
    background-color: #FF85A7;
}

QPushButton#PrimaryButton:pressed {
    background-color: #E05E84;
}

QPushButton#AccentButton {
    background-color: #00AEEC;
    border: none;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#AccentButton:hover {
    background-color: #22C0F7;
}

QPushButton#DangerButton {
    background-color: #3A2229;
    border: 1px solid #5E3240;
    color: #FF8FA3;
}

QPushButton#DangerButton:hover {
    background-color: #4D2A34;
}

QTabWidget::pane {
    border: none;
    background-color: transparent;
}

QTabBar::tab {
    background-color: transparent;
    color: #8A94A6;
    padding: 9px 18px;
    margin-right: 6px;
    border-bottom: 2px solid transparent;
    font-size: 14px;
    font-weight: 600;
}

QTabBar::tab:selected {
    color: #FB7299;
    border-bottom: 2px solid #FB7299;
}

QTabBar::tab:hover:!selected {
    color: #DCE2EE;
}

QListWidget {
    background-color: #141822;
    border: 1px solid #262E40;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 7px 8px;
    border-radius: 6px;
    margin: 1px 0px;
}

QListWidget::item:hover {
    background-color: #1E2433;
}

QListWidget::item:selected {
    background-color: #272F42;
    color: #FFFFFF;
}

QProgressBar {
    background-color: #10141D;
    border: 1px solid #262E40;
    border-radius: 5px;
    height: 10px;
    text-align: center;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00AEEC, stop:1 #FB7299);
    border-radius: 4px;
}

QLabel#BadgeQuality {
    background-color: #222B3E;
    color: #7CC7FF;
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeCDN {
    background-color: #1D332B;
    color: #6EE7B7;
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeError {
    background-color: #3B1E26;
    color: #FDA4AF;
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QScrollBar:vertical {
    background: #12151C;
    width: 8px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #2C3447;
    border-radius: 4px;
    min-height: 30px;
}

QScrollBar::handle:vertical:hover {
    background: #3D4863;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QCheckBox {
    spacing: 7px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3C4760;
    background-color: #11151E;
}

QCheckBox::indicator:checked {
    background-color: #FB7299;
    border-color: #FB7299;
}
"""
