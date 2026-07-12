import ctypes

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import cv2
import numpy as np
from PyQt6.QtCore import Qt, QRectF, QThread, pyqtSignal
from PyQt6.QtGui import QImage, QPainter, QPen, QColor, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from capture import WindowCapture
from window_picker import pick_window

_DISPLAY_W = 880


def _bgr_to_qimg(img):
    """numpy BGR -> QImage (deep copy so the buffer outlives the array)."""
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format.Format_RGB888).copy()


class _OcrWorker(QThread):
    done = pyqtSignal(list)

    def __init__(self, ocr, img):
        super().__init__()
        self._ocr = ocr
        self._img = img

    def run(self):
        try:
            self.done.emit(self._ocr.extract_text(self._img))
        except Exception as exc:
            print("OCR error:", exc)
            self.done.emit([])


class _ImageCanvas(QLabel):
    """Shows the screenshot and lets the user drag a selection rectangle."""

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setMinimumSize(520, 360)
        self.setStyleSheet("background-color:#0e1014; color:#5b6573;")
        self._start = None
        self._end = None
        self.on_select = None

    def show_hint(self, text):
        self.setPixmap(QPixmap())
        self.setText(text)

    def set_image(self, qimg):
        pm = QPixmap.fromImage(qimg)
        if pm.width() > _DISPLAY_W:
            pm = pm.scaledToWidth(_DISPLAY_W, Qt.TransformationMode.SmoothTransformation)
        self._pm = pm
        self.setPixmap(pm)
        self._start = self._end = None

    def _pos(self, e):
        p = e.position()
        if self.pixmap() is not None:
            p.setX(max(0.0, min(p.x(), self.pixmap().width())))
            p.setY(max(0.0, min(p.y(), self.pixmap().height())))
        return p

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.pixmap() is not None:
            self._start = self._pos(e)
            self._end = self._start

    def mouseMoveEvent(self, e):
        if self._start is not None:
            self._end = self._pos(e)
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        self._end = self._pos(e)
        self.update()
        pm = self.pixmap()
        if pm is not None and self.on_select is not None:
            r = QRectF(self._start, self._end).normalized()
            if r.width() < 4 or r.height() < 4:
                return
            ratio = (
                r.x() / pm.width(),
                r.y() / pm.height(),
                r.width() / pm.width(),
                r.height() / pm.height(),
            )
            self.on_select(ratio)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._start is not None and self._end is not None:
            p = QPainter(self)
            p.setPen(QPen(QColor(46, 204, 113), 2))
            p.setBrush(QColor(46, 204, 113, 40))
            p.drawRect(QRectF(self._start, self._end).normalized())
            p.end()


class CropDebugger(QWidget):
    """Pick a window, see what gets captured, drag a box, get its ratio + OCR it."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("截图调试 / OCR 区域选择器")
        self.resize(1180, 720)
        self.hwnd = None
        self.title = ""
        self.capture = None
        self.ocr = None
        self.ocr_lang = "japan"
        self.full_img = None
        self.ratio = None
        self._worker = None
        self._build()
        self._pick()

    def _build(self):
        root = QVBoxLayout(self)

        top = QHBoxLayout()
        self.src_btn = QPushButton("用 PrintWindow 抓取")
        self.src_btn.clicked.connect(lambda: self._grab(use_pw=True))
        self.mss_btn = QPushButton("用屏幕截图 (mss)")
        self.mss_btn.clicked.connect(lambda: self._grab(use_pw=False))
        self.refresh_btn = QPushButton("重新选择窗口")
        self.refresh_btn.clicked.connect(self._pick)
        top.addWidget(self.src_btn)
        top.addWidget(self.mss_btn)
        top.addWidget(self.refresh_btn)
        top.addStretch(1)
        root.addLayout(top)

        body = QHBoxLayout()

        self.canvas = _ImageCanvas()
        self.canvas.on_select = self._on_select
        body.addWidget(self.canvas, 1)

        side = QVBoxLayout()
        side.setSpacing(10)
        self.ratio_lbl = QLabel("选区比例: （在左侧图上拖动选择）")
        self.ratio_lbl.setStyleSheet("color:#2ecc71; font-family:Consolas,monospace; font-size:13px;")
        self.ratio_lbl.setWordWrap(True)
        side.addWidget(self.ratio_lbl)

        self.hint_lbl = QLabel("")
        self.hint_lbl.setStyleSheet("color:#7f8c9b; font-size:12px;")
        self.hint_lbl.setWordWrap(True)
        side.addWidget(self.hint_lbl)

        self.ocr_lbl = QLabel("OCR 结果将显示在这里")
        self.ocr_lbl.setStyleSheet("color:#f1f2f6; font-size:14px;")
        self.ocr_lbl.setWordWrap(True)
        side.addWidget(self.ocr_lbl, 1)

        self.ocr_btn = QPushButton("OCR 识别选区")
        self.ocr_btn.clicked.connect(self._run_ocr)
        self.lang_btn = QPushButton("语言: 日语 (japan)")
        self.lang_btn.clicked.connect(self._cycle_lang)
        side.addWidget(self.lang_btn)
        side.addWidget(self.ocr_btn)
        side_w = QWidget()
        side_w.setLayout(side)
        side_w.setFixedWidth(300)
        body.addWidget(side_w)

        root.addLayout(body, 1)

    def _pick(self):
        self.canvas.show_hint("请在弹出的窗口中选择游戏...")
        sel = pick_window()
        if sel is None:
            self.canvas.show_hint("未选择窗口")
            return
        self.hwnd, self.title = sel
        self.capture = WindowCapture(hwnd=self.hwnd)
        self._grab(use_pw=True)

    def _grab(self, use_pw=True):
        if self.capture is None:
            return
        rect = self.capture.get_window_rect()
        if rect is None:
            self.canvas.show_hint("无法获取窗口（可能已最小化）")
            return
        img = None
        method = ""
        if use_pw:
            img = self.capture._capture_printwindow(rect)
            method = "PrintWindow"
        if img is None:
            img = self.capture._capture_mss(rect)
            method = "mss(屏幕)"
        if img is None:
            self.canvas.show_hint("抓取失败")
            return
        self.full_img = img
        self.canvas.set_image(_bgr_to_qimg(img))
        self.ratio = None
        self.ratio_lbl.setText("方法: " + method + "  尺寸: " + str(img.shape[1]) + "x" + str(img.shape[0]))
        self.ocr_lbl.setText("现在在左侧图上拖动选择文字区域")

    def _on_select(self, ratio):
        self.ratio = ratio
        lr, tr, wr, hr = ratio
        txt = "CROP_RATIO = (" + _f(lr) + ", " + _f(tr) + ", " + _f(wr) + ", " + _f(hr) + ")"
        self.ratio_lbl.setText(txt)
        self.hint_lbl.setText("复制上方这行，粘贴到 main.py 的 CROP_RATIO 即可。")

    def _cycle_lang(self):
        langs = [("japan", "日语"), ("en", "英语"), ("ch", "中英"), ("korean", "韩语")]
        names = dict(langs)
        order = [l for l, _ in langs]
        i = (order.index(self.ocr_lang) + 1) % len(order)
        self.ocr_lang = order[i]
        self.lang_btn.setText("语言: " + names[self.ocr_lang] + " (" + self.ocr_lang + ")")
        self.ocr = None  # force reload with new lang

    def _ensure_ocr(self):
        if self.ocr is None:
            self.ocr_btn.setEnabled(False)
            self.ocr_btn.setText("正在加载 OCR 模型...")
            QApplication.processEvents()
            from ocr import GameOCR
            self.ocr = GameOCR(lang=self.ocr_lang)
            self.ocr_btn.setText("OCR 识别选区")

    def _run_ocr(self):
        if self.full_img is None or self.ratio is None:
            self.ocr_lbl.setText("请先拖动选择一个区域")
            return
        self._ensure_ocr()
        h, w = self.full_img.shape[:2]
        lr, tr, wr, hr = self.ratio
        x0, y0 = int(w * lr), int(h * tr)
        cw, ch = max(1, int(w * wr)), max(1, int(h * hr))
        region = self.full_img[y0:y0 + ch, x0:x0 + cw]

        self.ocr_lbl.setText("识别中...")
        self.ocr_btn.setEnabled(False)
        self._worker = _OcrWorker(self.ocr, region)
        self._worker.done.connect(self._show_ocr)
        self._worker.start()

    def _show_ocr(self, texts):
        self.ocr_btn.setEnabled(True)
        if not texts:
            self.ocr_lbl.setText("未识别到文字。\n可能原因：1)选区没对准  2)语言不对（点右上角切换）  3)文字太小/不清")
            return
        joined = " ".join(texts)
        self.ocr_lbl.setText("识别结果：\n" + joined)


def _f(v):
    return str(round(v, 3))


def main():
    app = QApplication([])
    dbg = CropDebugger()
    dbg.show()
    app.exec()


if __name__ == "__main__":
    main()
