import ctypes

# Make the process DPI aware to fix coordinate mismatch on Windows displays with scaling > 100%
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import difflib
import sys
import time

from PyQt6.QtCore import QTimer, QThread, pyqtSignal
from PyQt6.QtWidgets import QApplication

from config import config
from capture import WindowCapture
from ocr import GameOCR
from translator import create_translator, OCR_LANG_TO_SOURCE
from overlay import SubtitleOverlay
from window_picker import pick_window
from region_selector import select_region


class TranslateWorker(QThread):
    """Runs translation on a background thread so the UI stays responsive.

    Streams chunks back to the main thread via signals, letting the subtitle
    update incrementally without blocking the OCR timer.
    """

    chunk = pyqtSignal(str)
    finished_text = pyqtSignal(str, float)  # (full_text, elapsed_seconds)

    def __init__(self, translator, text):
        super().__init__()
        self._translator = translator
        self._text = text

    def run(self):
        t0 = time.time()
        accumulated = []

        def on_chunk(delta):
            accumulated.append(delta)
            self.chunk.emit("".join(accumulated))

        try:
            result = self._translator.translate_stream(self._text, on_chunk=on_chunk)
        except Exception as exc:
            print("[translate-thread] error:", exc)
            result = self._text
        self.finished_text.emit(result, time.time() - t0)


class GameTranslatorAgent:
    def __init__(self, target_window_title, hwnd=None, app=None, crop_ratio=None):
        self.target_window_title = target_window_title
        self.crop_ratio = crop_ratio
        self.last_text = ""
        self._translate_worker = None

        print(config)

        # --- Show the overlay FIRST so it appears even if later init fails ---
        self.app = app if app is not None else QApplication(sys.argv)
        # Tool-window-only app: prevent Qt from quitting when it sees no "main" window.
        self.app.setQuitOnLastWindowClosed(False)
        # Ensure background threads are stopped before the process exits.
        self.app.aboutToQuit.connect(self._cleanup_threads)
        self.overlay = SubtitleOverlay(font_size=config.overlay_font_size)
        self.overlay.update_text("初始化中...")
        self.overlay.show()

        # --- Heavy init (each guarded so the overlay stays alive) ---
        self.capture = None
        self.ocr = None
        self.translator = None

        try:
            print("Initializing Screen Capture...")
            self.capture = WindowCapture(target_window_title, hwnd=hwnd)
        except Exception as exc:
            self.overlay.update_text("窗口抓取失败: " + str(exc)[:120])
            print("[init] capture failed:", exc)

        try:
            print("Initializing Translator...")
            proxy = config.proxy_url if config.use_proxy else None
            source_lang = OCR_LANG_TO_SOURCE.get(config.ocr_lang, "ja")
            self.translator = create_translator(
                provider=config.translator_provider,
                source_lang=source_lang,
                target_lang="zh-CN",
                api_key=config.translator_api_key,
                fallbacks=config.translator_fallbacks,
                proxy_url=proxy,
                llm_config=config.llm_config_dict(),
            )
        except Exception as exc:
            self.overlay.update_text("翻译器初始化失败: " + str(exc)[:120])
            print("[init] translator failed:", exc)

        try:
            print("Initializing OCR (PaddleOCR)...")
            self.ocr = GameOCR(
                lang=config.ocr_lang,
                min_confidence=config.ocr_min_confidence,
            )
        except Exception as exc:
            self.overlay.update_text("OCR初始化失败: " + str(exc)[:120])
            print("[init] OCR failed:", exc)

        # --- Timers (callbacks are guarded so PyQt6 won't crash on errors) ---
        self.timer = QTimer()
        self.timer.timeout.connect(self._safe_process_frame)
        self.timer.start(config.ocr_interval_ms)

        self.pos_timer = QTimer()
        self.pos_timer.timeout.connect(self._safe_update_position)
        self.pos_timer.start(50)

    def _cleanup_threads(self):
        """Stop background threads gracefully before the process exits."""
        if self._translate_worker is not None and self._translate_worker.isRunning():
            print("[shutdown] waiting for translate thread...")
            self._translate_worker.quit()
            self._translate_worker.wait(5000)
            print("[shutdown] translate thread stopped")

    def _safe_update_position(self):
        try:
            self.update_overlay_position()
        except Exception as exc:
            print("[pos_timer] error:", exc)

    def _safe_process_frame(self):
        try:
            self.process_frame()
        except Exception as exc:
            print("[frame_timer] error:", exc)

    def update_overlay_position(self):
        if self.capture is None:
            return
        rect = self.capture.get_window_rect()
        if rect:
            self.overlay.update_position(rect)
        else:
            self.overlay.update_text("找不到窗口: " + self.target_window_title)

    def process_frame(self):
        if self.capture is None or self.ocr is None or self.translator is None:
            return

        t_start = time.time()
        img, rect = self.capture.capture(crop_ratio=self.crop_ratio)
        if img is None:
            self.overlay.update_text("找不到窗口: " + self.target_window_title)
            return

        if not self.overlay.isVisible():
            self.overlay.update_position(rect)

        t_ocr_start = time.time()
        texts = self.ocr.extract_text(img)
        t_ocr = time.time() - t_ocr_start
        if not texts:
            print("[frame] OCR: no text found (" + str(round(t_ocr, 2)) + "s)")
            return

        combined_original_text = " ".join(texts)
        print("[OCR] (" + str(round(t_ocr, 2)) + "s) " + combined_original_text)

        similarity = 0.0
        if self.last_text:
            similarity = difflib.SequenceMatcher(
                None, combined_original_text, self.last_text
            ).ratio()
        print("[frame] similarity=" + str(round(similarity, 2)) + " threshold=0.85")

        if similarity < 0.85:
            if self._translate_worker is not None and self._translate_worker.isRunning():
                print("[frame] previous translation still running, skipping")
                return

            self.overlay.update_text("翻译中...")

            def on_chunk(full_text):
                self.overlay.update_text(full_text)

            def on_done(result, elapsed):
                self._translate_worker = None
                if result:
                    self.overlay.update_text(result)
                print("[translate] (" + str(round(elapsed, 2)) + "s) " + result)
                print("[frame] total=" + str(round(time.time() - t_start, 2)) + "s "
                      "(OCR=" + str(round(t_ocr, 2)) + "s + translate=" + str(round(elapsed, 2)) + "s)")

            self._translate_worker = TranslateWorker(self.translator, combined_original_text)
            self._translate_worker.chunk.connect(on_chunk)
            self._translate_worker.finished_text.connect(on_done)
            # When the thread exits, clear the reference so it can be GC'd.
            self._translate_worker.finished.connect(lambda: setattr(self, "_translate_worker", None))
            self._translate_worker.start()

            self.last_text = combined_original_text

    def run(self):
        print("Starting Game Translator Agent targeting: '" + self.target_window_title + "'")
        sys.exit(self.app.exec())


def main():
    import traceback

    app = QApplication(sys.argv)

    print("请在弹出的窗口中选择要翻译的游戏...")
    selection = pick_window()
    if selection is None:
        print("未选择窗口，程序退出。")
        return
    hwnd, title = selection
    print("已选择窗口: " + title + " (hwnd=" + str(hwnd) + ")")

    # Region selection: drag a box over the dialogue text area.
    # Cached per-game in regions.json; first run shows a selector dialog.
    temp_capture = WindowCapture(title, hwnd=hwnd)
    crop_ratio, chosen_provider, chosen_model, chosen_proxy, chosen_proxy_url = select_region(
        temp_capture, title,
        current_provider=config.translator_provider,
        current_model=config.llm_model,
        current_proxy=config.use_proxy,
        current_proxy_url=config.proxy_url,
    )
    if crop_ratio is None:
        print("[main] 未选择区域，将识别整个窗口")
    else:
        print("[main] 区域设定: " + str(crop_ratio))

    # Apply runtime overrides from the region selector (without writing to .env).
    if chosen_provider:
        config.translator_provider = chosen_provider
        print("[main] 翻译引擎: " + chosen_provider)
    if chosen_model:
        config.llm_model = chosen_model
        print("[main] LLM 模型: " + chosen_model)
    if chosen_proxy is not None:
        config.use_proxy = chosen_proxy
        if chosen_proxy_url:
            config.proxy_url = chosen_proxy_url
        if chosen_proxy:
            print("[main] 代理已开启: " + config.proxy_url)
        else:
            print("[main] 代理已关闭")

    agent = GameTranslatorAgent(
        target_window_title=title,
        hwnd=hwnd,
        app=app,
        crop_ratio=crop_ratio,
    )
    try:
        agent.run()
    except Exception:
        traceback.print_exc()
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.critical(None, "错误", traceback.format_exc()[:2000])


if __name__ == "__main__":
    main()
