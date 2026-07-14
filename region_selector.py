"""Interactive dialogue-box region selector.

Shows a screenshot of the chosen game window and lets the user drag a box over
the dialogue area. Also lets the user pick the translation provider.
Selections are cached in regions.json keyed by window title.
"""

import json
import os

from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QImage, QPainter, QPen, QColor, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QCheckBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "regions.json")
_DISPLAY_W = 980

PROVIDERS = {
    "llm": "LLM (AI翻译，质量最佳)",
    "google": "Google (免费，可能被限流)",
    "mymemory": "MyMemory (免费，无需Key)",
    "deepl": "DeepL (需Key，质量高)",
    "microsoft": "微软 Azure (需Key)",
    "papago": "Papago (需Key，日韩语最佳)",
    "yandex": "Yandex (需Key)",
    "libre": "LibreTranslate (需Key)",
}


def _bgr_to_qpixmap(img_bgr):
    import cv2
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    qimg = QImage(
        rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format.Format_RGB888
    ).copy()
    pm = QPixmap.fromImage(qimg)
    if pm.width() > _DISPLAY_W:
        pm = pm.scaledToWidth(_DISPLAY_W, Qt.TransformationMode.SmoothTransformation)
    return pm


def _load_cache():
    try:
        with open(_CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_cached_ratio(title):
    data = _load_cache()
    entry = data.get(title)
    if entry is None:
        return None
    if isinstance(entry, list):
        return tuple(entry)
    val = entry.get("ratio")
    return tuple(val) if val else None


def load_cached_provider(title):
    data = _load_cache()
    entry = data.get(title)
    if isinstance(entry, dict):
        return entry.get("provider")
    return None


def save_cached(title, ratio, provider=None):
    try:
        data = _load_cache()
        data[title] = {"ratio": list(ratio) if ratio else None, "provider": provider}
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print("[region] failed to save cache:", exc)


def save_cached_ratio(title, ratio):
    save_cached(title, ratio)


class _DragLabel(QLabel):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._start = None
        self._end = None
        self._pm = None
        self.on_region = None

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
            p.setPen(QPen(QColor(46, 204, 113), 2))
            p.setBrush(QColor(46, 204, 113, 35))
            p.drawRect(QRectF(self._start, self._end).normalized())
            p.end()


def _f(v):
    return str(round(v, 3))


class RegionSelectorDialog(QDialog):
    def __init__(self, screenshot, title, cached_ratio=None, current_provider=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择对话框区域与翻译引擎")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(1020, 760)
        self._ratio = cached_ratio
        self._title = title
        self._provider = current_provider
        self._capture = None
        self._build(screenshot)

    def _build(self, screenshot):
        root = QVBoxLayout(self)
        root.addWidget(QLabel("在下方游戏画面上，用鼠标拖动选取对话文字所在的区域。"))
        self.ratio_label = QLabel(self._ratio_text())
        self.ratio_label.setStyleSheet("color: #2ecc71; font-family: Consolas, monospace; font-size: 13px; padding: 4px 6px;")
        root.addWidget(self.ratio_label)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        self.canvas = _DragLabel()
        self.canvas.on_region = self._on_region
        self.canvas.set_pixmap_data(_bgr_to_qpixmap(screenshot))
        il.addWidget(self.canvas)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)
        root.addWidget(self._build_provider_row())
        root.addLayout(self._build_buttons())

    def _build_provider_row(self):
        row = QHBoxLayout()
        row.addWidget(QLabel("翻译引擎:"))
        self.provider_combo = QComboBox()
        keys = list(PROVIDERS.keys())
        for key in keys:
            self.provider_combo.addItem(PROVIDERS[key], key)
        cur = self._provider if self._provider in PROVIDERS else "llm"
        self.provider_combo.setCurrentIndex(keys.index(cur))
        self.provider_combo.currentIndexChanged.connect(self._on_provider_change)
        row.addWidget(self.provider_combo, 1)
        self.model_label = QLabel("模型:")
        self.model_input = QLineEdit()
        self.model_input.setPlaceholderText("glm-4-flash")
        self.model_input.setMaximumWidth(160)
        row.addWidget(self.model_label)
        row.addWidget(self.model_input)

        self.proxy_check = QCheckBox("使用代理")
        self.proxy_check.toggled.connect(self._on_proxy_toggle)
        row.addWidget(self.proxy_check)
        self.proxy_input = QLineEdit()
        self.proxy_input.setPlaceholderText("socks5://127.0.0.1:20808")
        self.proxy_input.setMaximumWidth(200)
        row.addWidget(self.proxy_input)

        w = QWidget()
        w.setLayout(row)
        return w

    def _build_buttons(self):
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
        return buttons

    def _on_provider_change(self):
        self._provider = self.provider_combo.currentData()
        is_llm = self._provider == "llm"
        self.model_label.setVisible(is_llm)
        self.model_input.setVisible(is_llm)
        self.proxy_check.setVisible(not is_llm)
        self.proxy_input.setVisible(not is_llm and self.proxy_check.isChecked())

    def _on_proxy_toggle(self, checked):
        self.proxy_input.setVisible(checked)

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
        self.status.setText("选区已设定")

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

    def selected_provider(self):
        return self._provider

    def selected_model(self):
        m = self.model_input.text().strip()
        return m if m else None

    def selected_proxy(self):
        """Return (use_proxy, proxy_url). Returns (None, None) for LLM."""
        if self._provider == "llm":
            return None, None
        return self.proxy_check.isChecked(), self.proxy_input.text().strip()


def select_region(capture, title, current_provider=None, current_model=None,
         current_proxy=False, current_proxy_url=None):
    """Show selector, return (crop_ratio, provider, model, use_proxy, proxy_url)."""
    cached = load_cached_ratio(title)
    cached_provider = load_cached_provider(title)
    if cached is not None:
        print("[region] cached ratio: " + str(cached))
    img, _ = capture.capture()
    if img is None:
        print("[region] cannot capture, skipping")
        return cached, cached_provider, None, None, None
    init_provider = cached_provider or current_provider
    dlg = RegionSelectorDialog(img, title, cached_ratio=cached, current_provider=init_provider)
    dlg.set_capture(capture)
    if current_model:
        dlg.model_input.setText(current_model)
    if current_proxy:
        dlg.proxy_check.setChecked(True)
    if current_proxy_url:
        dlg.proxy_input.setText(current_proxy_url)
    dlg._on_provider_change()
    if cached is not None:
        dlg.status.setText("已加载上次设定，可直接点“确定”")
    if dlg.exec() == QDialog.DialogCode.Accepted:
        ratio = dlg.selected_ratio()
        provider = dlg.selected_provider()
        model = dlg.selected_model()
        use_proxy, proxy_url = dlg.selected_proxy()
        save_cached(title, ratio, provider)
        print("[region] saved: ratio=" + str(ratio) + " provider=" + str(provider))
        return ratio, provider, model, use_proxy, proxy_url
    return cached, cached_provider, None, None, None
