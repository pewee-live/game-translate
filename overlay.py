import ctypes

from config import config

from PyQt6.QtCore import QPropertyAnimation, Qt, QRect
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QLabel,
    QVBoxLayout,
    QWidget,
)

# Click-through: make the overlay invisible to mouse hit-testing so the player
# can still interact with the game underneath the subtitle bar.
_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020

_BOTTOM_INSET = config.overlay_bottom_inset
_MAX_BAR_HEIGHT = config.overlay_max_height
_MIN_BAR_WIDTH = config.overlay_min_width


class SubtitleOverlay(QWidget):
    def __init__(self, font_size=16):
        super().__init__()
        self._target_width = 800
        self._clickthrough_done = False
        self._last_geo = None
        self._font_size = font_size
        self._build()

    def _build(self):
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.setStyleSheet(
            "SubtitleOverlay { background-color: rgba(12, 12, 18, 200); border-radius: 12px; }"
        )

        box = QVBoxLayout(self)
        box.setContentsMargins(18, 10, 18, 12)

        self.label = QLabel("等待游戏窗口...")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setStyleSheet("color: #ffffff; font-weight: 600; background: transparent;")
        self.label.setFont(QFont("Microsoft YaHei", self._font_size))

        # Soft dark glow behind the glyphs for legibility on bright backgrounds.
        glow = QGraphicsDropShadowEffect(self.label)
        glow.setBlurRadius(14)
        glow.setColor(Qt.GlobalColor.black)
        glow.setOffset(0, 1)
        self.label.setGraphicsEffect(glow)
        box.addWidget(self.label)

        # Use native windowOpacity instead of QGraphicsOpacityEffect.
        # Graphics effects on the parent widget conflict with the child's
        # drop-shadow effect under WA_TranslucentBackground, causing
        # "A paint device can only be painted by one painter at a time".
        self.setWindowOpacity(1.0)

        self.resize(800, 60)

    # --------------------------------------------------------------- plumbing
    def showEvent(self, event):
        super().showEvent(event)
        self._enable_click_through()

    def _enable_click_through(self):
        if self._clickthrough_done:
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            ex = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            user32.SetWindowLongW(
                hwnd, _GWL_EXSTYLE, ex | _WS_EX_LAYERED | _WS_EX_TRANSPARENT
            )
            self._clickthrough_done = True
        except Exception:
            pass

    def _fade(self, start, end, duration=180):
        # Animate the native windowOpacity so we don't need QGraphicsOpacityEffect
        # (which conflicts with the label's QGraphicsDropShadowEffect).
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(duration)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.start()

    # --------------------------------------------------------------- public
    def update_text(self, text, animate=True):
        if text == self.label.text():
            return
        self.label.setText(text)
        self._fit_to_text()
        if animate:
            self._fade(0.15, 1.0)

    def update_position(self, game_rect):
        if not game_rect:
            return

        # Win32 GetWindowRect returns physical pixels, but Qt6 (with its default
        # high-DPI scaling) expects logical/device-independent pixels in
        # setGeometry. Convert by dividing by the device pixel ratio.
        ratio = self.devicePixelRatio() or 1.0
        if ratio != 1.0:
            gx = game_rect["left"] / ratio
            gy = game_rect["top"] / ratio
            gw = game_rect["width"] / ratio
            gh = game_rect["height"] / ratio
        else:
            gx, gy = game_rect["left"], game_rect["top"]
            gw, gh = game_rect["width"], game_rect["height"]

        self._target_width = max(_MIN_BAR_WIDTH, int(gw))
        self._fit_to_text()

        bar_h = self.height()
        x = int(gx)
        y = int(gy + gh - bar_h - _BOTTOM_INSET)

        # Keep the bar on-screen across multi-monitor setups.
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableVirtualGeometry()
            x = max(avail.left(), min(x, avail.right() - self.width()))
            y = max(avail.top(), min(y, avail.bottom() - bar_h))

        geo = QRect(x, y, self.width(), bar_h)
        if self._last_geo != geo:
            self.setGeometry(geo)
            self._last_geo = geo
        if not self.isVisible():
            self.show()

    # --------------------------------------------------------------- sizing
    def _fit_to_text(self):
        max_w = max(_MIN_BAR_WIDTH, self._target_width - 36)
        fm = QFontMetrics(self.label.font())
        line_h = fm.height()
        wrapped = 0
        for paragraph in self.label.text().split("\n"):
            if not paragraph:
                wrapped += 1
                continue
            cur = ""
            for ch in paragraph:
                if fm.horizontalAdvance(cur + ch) > max_w and cur:
                    wrapped += 1
                    cur = ch
                else:
                    cur += ch
            wrapped += 1
        h = min(_MAX_BAR_HEIGHT, max(line_h, wrapped * line_h) + 34)
        self.resize(self._target_width, h)
