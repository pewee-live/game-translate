import sys
import ctypes

# Make the process DPI aware to fix coordinate mismatch on Windows displays with scaling > 100%
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import time
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
from capture import WindowCapture
from ocr import GameOCR
from translator import TextTranslator
from overlay import SubtitleOverlay


class GameTranslatorAgent:
    def __init__(
        self, target_window_title, use_proxy=False, proxy_url=None, crop_ratio=None
    ):
        self.target_window_title = target_window_title
        self.crop_ratio = crop_ratio

        print("Initializing Screen Capture...")
        self.capture = WindowCapture(target_window_title)

        print("Initializing OCR (PaddleOCR)...")
        # en japan ....
        self.ocr = GameOCR(lang="japan")

        print("Initializing Translator...")
        proxies = None
        if use_proxy and proxy_url:
            proxies = {"http": proxy_url, "https": proxy_url}
            print(f"Using proxy: {proxy_url}")

        self.translator = TextTranslator(target_lang="zh-CN", proxies=proxies)

        print("Initializing UI Overlay...")
        self.app = QApplication(sys.argv)
        self.overlay = SubtitleOverlay()
        self.overlay.show()

        self.timer = QTimer()
        self.timer.timeout.connect(self.process_frame)
        self.timer.start(1000)  # Run every 1000 ms (1 FPS)

        self.last_text = ""

    def process_frame(self):
        img, rect = self.capture.capture(crop_ratio=self.crop_ratio)
        if img is None:
            self.overlay.update_text(f"找不到窗口: {self.target_window_title}")
            return

        self.overlay.update_position(rect)

        texts = self.ocr.extract_text(img)
        if not texts:
            return

        combined_original_text = " ".join(texts)
        print(f"[OCR] 识别到文字: {combined_original_text}")

        import difflib

        # Calculate similarity with the last translated text
        similarity = 0.0
        if self.last_text:
            similarity = difflib.SequenceMatcher(
                None, combined_original_text, self.last_text
            ).ratio()

        # Only translate if similarity is less than 85% (to ignore minor OCR jitters)
        if similarity < 0.85:
            translated_text = self.translator.translate(combined_original_text)

            if translated_text:
                self.overlay.update_text(translated_text)

            self.last_text = combined_original_text

    def run(self):
        print(f"Starting Game Translator Agent targeting: '{self.target_window_title}'")
        sys.exit(self.app.exec())


if __name__ == "__main__":
    # Settings
    TARGET_WINDOW = "Notepad"

    # Proxy Settings
    USE_PROXY = True
    # Default is 127.0.0.1:10808 (e.g. for v2ray/clash). Change if your proxy port is different.
    PROXY_URL = "socks5://127.0.0.1:20808"

    # Region Cropping Settings
    # To only recognize a specific part of the window (like the dialogue box at the bottom), set this.
    # Format: (left_ratio, top_ratio, width_ratio, height_ratio) where values are 0.0 ~ 1.0
    # For example, to only capture the bottom 30% of the window: (0.0, 0.7, 1.0, 0.3)
    # Set to None to capture the entire window.
    # CROP_RATIO = None
    CROP_RATIO = (0.2, 0.1, 0.6, 0.6)
    agent = GameTranslatorAgent(
        TARGET_WINDOW, use_proxy=USE_PROXY, proxy_url=PROXY_URL, crop_ratio=CROP_RATIO
    )
    agent.run()
