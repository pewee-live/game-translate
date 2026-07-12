"""Interactive dialogue-box region selector.

Shows a screenshot of the chosen game window and lets the user drag a box over
the dialogue area. The selection is cached in regions.json keyed by window title,
so the same game only needs to be configured once.
"""

import json
import os

from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QImage, QPainter, QPen, QColor, QPixmap, QFont
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "regions.json")
_DISPLAY_W = 980


def _bgr_to_qpixmap(img_bgr):
    """numpy BGR array -> QPixmap, scaled to fit the selector display."""
    import cv2

    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    qimg = QImage(
        rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format.Format_RGB888
    ).copy()
    pm = QPixmap.fromImage(qimg)
    if pm.width() > _DISPLAY_W:
        pm = pm.scaledToWidth(_DISPLAY_W, Qt.TransformationMode.SmoothTransformation)
    return pm


def load_cached_ratio(title):
    """Return cached crop_ratio for *title*, or None."""
    try:
        with open(_CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return tuple(data.get(title))
    except Exception:
        return None


def save_cached_ratio(title, ratio):
    """Persist crop_ratio for *title* into the cache file."""
    try:
        data = {}
        if os.path.exists(_CACHE_FILE):
            with open(_CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        data[title] = list(ratio)
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print("[region] failed to save cache:", exc)


class _DragLabel(QLabel):
    """A QLabel showing the screenshot that captures a dragged rectangle."""

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._start = None
        self._end = None
        self._pm = None
        self.on_region = None  # callback(ratio_tuple_or_None)

    def set_pixmap_data(self, pm):
        self._pm = pm
        self.setPixmap(pm)
        self._start = self._end = None

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._pm is not None:
            self._start = self._clip(e.position())
            self._end = QPointF(self._start)

    def mouseMoveEvent(self, e):
        if self._start is not None:
            self._end = self._clip(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        self._end = self._clip(e.position())
        self.update()
        if self._pm is None or self.on_region is None:
            return
        r = QRectF(self._start, self._end).normalized()
        if r.width() < 6 or r.height() < 6:
            return
        ratio = (
            r.x() / self._pm.width(),
            r.y() / self._pm.height(),
            r.width() / self._pm.width(),
            r.height() / self._pm.height(),
        )
        self.on_region(ratio)

    def _clip(self, pos):
        if self._pm is not None:
            pos.setX(max(0.0, min(pos.x(), self._pm.width())))
            pos.setY(max(0.0, min(pos.y(), self._pm.height())))
        return pos

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._start is not None and self._end is not None:
            p = QPainter(self)
            pen = QPen(QColor(46, 204, 113), 2)
            p.setPen(pen)
            p.setBrush(QColor(46, 204, 113, 35))
            p.drawRect(QRectF(self._start, self._end).normalized())
            p.end()


class RegionSelectorDialog(QDialog):
    """Modal dialog: drag a box on the game screenshot to set the OCR region."""

    def __init__(self, screenshot, title, cached_ratio=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择对话框区域")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(1020, 720)
        self._ratio = cached_ratio
        self._title = title

        root = QVBoxLayout(self)

        hint = QLabel(
            "在下方游戏画面上，用鼠标拖动选取对话文字所在的区域。"
        )
        hint.setStyleSheet("font-size: 14px; padding: 6px;")
        root.addWidget(hint)

        self.ratio_label = QLabel(self._ratio_text())
        self.ratio_label.setStyleSheet(
            "color: #2ecc71; font-family: Consolas, monospace; font-size: 13px; padding: 4px 6px;"
        )
        root.addWidget(self.ratio_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = _DragLabel()
        self.canvas.on_region = self._on_region
        pm = _bgr_to_qpixmap(screenshot)
        self.canvas.set_pixmap_data(pm)
        inner_layout.addWidget(self.canvas)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        self.status = QLabel("")
        self.status.setStyleSheet("color: #7f8c9b;")
        buttons.addWidget(self.status)
        buttons.addStretch(1)

        regrab_btn = QPushButton("重新截图")
        regrab_btn.clicked.connect(self._regrab)
        buttons.addWidget(regrab_btn)

        clear_btn = QPushButton("清除选区 (整个窗口)")
        clear_btn.clicked.connect(self._clear)
        buttons.addWidget(clear_btn)

        ok_btn = QPushButton("确定")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        buttons.addWidget(ok_btn)

        skip_btn = QPushButton("跳过")
        skip_btn.clicked.connect(self._skip)
        buttons.addWidget(skip_btn)

        root.addLayout(buttons)

        self._capture = None  # set by caller via set_capture

    def set_capture(self, capture):
        self._capture = capture

    def _ratio_text(self):
        if self._ratio is None:
            return "当前: 整个窗口（未裁剪）"
        lr, tr, wr, hr = self._ratio
        return "CROP_RATIO = (" + _f(lr) + ", " + _f(tr) + ", " + _f(wr) + ", " + _f(hr) + ")"

    def _on_region(self, ratio):
        self._ratio = ratio
        self.ratio_label.setText(self._ratio_text())
        self.status.setText("选区已设定，点“确定”开始翻译")

    def _clear(self):
        self._ratio = None
        self.ratio_label.setText(self._ratio_text())
        self.status.setText("")

    def _regrab(self):
        if self._capture is None:
            return
        rect = self._capture.get_window_rect()
        if rect is None:
            self.status.setText("无法获取窗口")
            return
        img, _ = self._capture.capture()
        if img is None:
            self.status.setText("截图失败")
            return
        self.canvas.set_pixmap_data(_bgr_to_qpixmap(img))
        self.status.setText("")

    def _skip(self):
        self._ratio = None
        self.reject()

    def selected_ratio(self):
        return self._ratio


def _f(v):
    return str(round(v, 3))


def select_region(capture, title):
    """Show the selector and return the chosen crop_ratio, or None.

    Tries to use a cached ratio first. Returns None if the user skips or if the
    screenshot can't be captured.
    """
    cached = load_cached_ratio(title)
    if cached is not None:
        print("[region] found cached ratio for '" + title + "': " + str(cached))

    img, _ = capture.capture()
    if img is None:
        print("[region] cannot capture screenshot, skipping region selection")
        return cached  # may be None

    dlg = RegionSelectorDialog(img, title, cached_ratio=cached)
    dlg.set_capture(capture)

    if cached is not None:
        dlg.status.setText(
            "已加载上次保存的区域。可重新拖动覆盖，或直接点“确定”。"
        )

    if dlg.exec() == QDialog.DialogCode.Accepted:
        ratio = dlg.selected_ratio()
        if ratio is not None:
            save_cached_ratio(title, ratio)
            print("[region] saved ratio for '" + title + "': " + str(ratio))
        return ratio

    # User clicked "skip" -> use cache (or None = whole window)
    return cached
