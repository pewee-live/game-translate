import ctypes

import cv2
import numpy as np
import win32gui
import win32ui
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

_PW_RENDERFULLCONTENT = 0x00000002

_IGNORED_TITLES = {
    "program manager",
    "windows input experience",
    "msctfime ui",
    "default ime",
    "settings",
    "search",
    "startmenuexperiencehost",
    "shellexperiencehost",
    "corewindow",
}

_PREVIEW_MAX_W = 380


def list_windows():
    """Return [(hwnd, title)] for every visible top-level window with a title."""
    results = []

    def _cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd)
        if not title or not title.strip():
            return True
        if title.lower() in _IGNORED_TITLES:
            return True
        results.append((hwnd, title))
        return True

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception:
        pass
    return results


def capture_thumbnail(hwnd):
    """Grab a scaled QPixmap of a window via PrintWindow, or None on failure."""
    try:
        if win32gui.IsIconic(hwnd):
            return None
        l, t, r, b = win32gui.GetWindowRect(hwnd)
    except Exception:
        return None
    w, h = r - l, b - t
    if w <= 0 or h <= 0:
        return None

    hwnd_dc = win32gui.GetWindowDC(hwnd)
    mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
    save_dc = mfc_dc.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(mfc_dc, w, h)
    save_dc.SelectObject(bitmap)

    ok = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), _PW_RENDERFULLCONTENT)

    info = bitmap.GetInfo()
    raw = bitmap.GetBitmapBits(True)
    try:
        img = np.frombuffer(raw, dtype=np.uint8).reshape(info["bmHeight"], info["bmWidth"], 4)
    except Exception:
        img = None

    win32gui.DeleteObject(bitmap.GetHandle())
    save_dc.DeleteDC()
    mfc_dc.DeleteDC()
    win32gui.ReleaseDC(hwnd, hwnd_dc)

    if ok != 1 or img is None or float(img.mean()) < 1.0:
        return None

    rgb = cv2.cvtColor(img, cv2.COLOR_BGRA2RGB)
    qimg = QImage(rgb.data, info["bmWidth"], info["bmHeight"], info["bmWidth"] * 3, QImage.Format.Format_RGB888)
    pm = QPixmap.fromImage(qimg)
    if pm.width() > _PREVIEW_MAX_W:
        pm = pm.scaledToWidth(_PREVIEW_MAX_W, Qt.TransformationMode.SmoothTransformation)
    return pm


class WindowPickerDialog(QDialog):
    """Modal dialog to pick a window. Shows a live thumbnail of the selection."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择要翻译的游戏窗口")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(780, 540)
        self._current_hwnd = None
        self._all = []
        self._build()
        self._reload()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh_thumbnail)
        self._timer.start(700)

    def _build(self):
        root = QVBoxLayout(self)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("搜索:"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("输入标题关键字过滤")
        self.search.textChanged.connect(self._apply_filter)
        bar.addWidget(self.search, 1)
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self._reload)
        bar.addWidget(refresh_btn)
        root.addLayout(bar)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.itemSelectionChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())
        splitter.addWidget(self.list)

        self.preview = QLabel("选中左侧窗口以预览画面")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumWidth(400)
        self.preview.setStyleSheet("background-color: #14161c; color: #7a8290; border-radius: 10px; font-size: 13px;")
        self.preview_w = QWidget()
        pl = QVBoxLayout(self.preview_w)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.preview)
        splitter.addWidget(self.preview_w)
        splitter.setSizes([340, 440])
        root.addWidget(splitter, 1)

        self.count_label = QLabel("")
        self.count_label.setStyleSheet("color: #6a7280;")

        buttons = QHBoxLayout()
        buttons.addWidget(self.count_label)
        buttons.addStretch(1)
        ok_btn = QPushButton("确定")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._confirm)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(ok_btn)
        buttons.addWidget(cancel_btn)
        root.addLayout(buttons)

    def _reload(self):
        self._all = list_windows()
        self._apply_filter()

    def _apply_filter(self):
        kw = self.search.text().strip().lower()
        self.list.clear()
        self._current_hwnd = None
        count = 0
        for hwnd, title in self._all:
            if kw and kw not in title.lower():
                continue
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, (hwnd, title))
            self.list.addItem(item)
            count += 1
        self.count_label.setText("共 " + str(count) + " 个窗口")
        self.preview.setText("选中左侧窗口以预览画面")
        self.preview.setPixmap(QPixmap())

    def _on_select(self):
        items = self.list.selectedItems()
        if not items:
            self._current_hwnd = None
            return
        hwnd, _title = items[0].data(Qt.ItemDataRole.UserRole)
        self._current_hwnd = hwnd
        self._refresh_thumbnail()

    def _refresh_thumbnail(self):
        hwnd = self._current_hwnd
        if hwnd is None:
            return
        if not win32gui.IsWindow(hwnd):
            self.preview.setText("窗口已关闭")
            self.preview.setPixmap(QPixmap())
            return
        pm = capture_thumbnail(hwnd)
        if pm is None:
            self.preview.setText("无法预览\n(窗口可能已最小化或独占全屏)")
            self.preview.setPixmap(QPixmap())
        else:
            self.preview.setPixmap(pm)

    def _confirm(self):
        if not self.list.selectedItems():
            return
        self.accept()

    def selected(self):
        """Return (hwnd, title) for the chosen window, or None."""
        items = self.list.selectedItems()
        if not items:
            return None
        return items[0].data(Qt.ItemDataRole.UserRole)


def pick_window():
    """Show the picker and block until the user chooses. Return (hwnd, title) or None."""
    dlg = WindowPickerDialog()
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.selected()
    return None
