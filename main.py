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


def _global_excepthook(exc_type, exc_value, exc_tb):
    """Catch unhandled exceptions (including in QThread slots) and print them."""
    import traceback
    print("=" * 50)
    print("[FATAL] Unhandled exception:")
    traceback.print_exception(exc_type, exc_value, exc_tb)
    print("=" * 50)


sys.excepthook = _global_excepthook


class TranslateWorker(QThread):
    """Background translation thread. The agent keeps refs alive via
    _worker_refs to prevent premature GC, and uses deleteLater() on finish.
    """

    chunk = pyqtSignal(str)
    finished_text = pyqtSignal(str, float)

    def __init__(self, translator, text, tag=""):
        super().__init__()
        self._translator = translator
        self._text = text
        self._tag = tag
        self._abort = False

    def request_abort(self):
        self._abort = True

    def run(self):
        t0 = time.time()
        accumulated = []

        def on_chunk(delta):
            if self._abort:
                return
            accumulated.append(delta)
            self.chunk.emit("".join(accumulated))

        print("[" + self._tag + "] thread started")
        try:
            result = self._translator.translate_stream(self._text, on_chunk=on_chunk)
        except Exception as exc:
            print("[" + self._tag + "] thread error: " + str(exc)[:160])
            result = self._text
        elapsed = time.time() - t0
        print("[" + self._tag + "] thread finished in " + str(round(elapsed, 2)) + "s")
        self.finished_text.emit(result, elapsed)


class GameTranslatorAgent:
    def __init__(self, target_window_title, hwnd=None, app=None, crop_ratio=None):
        self.target_window_title = target_window_title
        self.crop_ratio = crop_ratio
        self.last_text = ""
        self._translate_worker = None
        self._worker_refs = []  # keep worker refs alive until finished
        self._worker_seq = 0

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
        workers = list(self._worker_refs)
        if not workers:
            return
        print("[shutdown] " + str(len(workers)) + " worker(s) running, waiting...")
        for w in workers:
            if w.isRunning():
                w.request_abort()
                w.wait(10000)
        self._worker_refs.clear()
        self._translate_worker = None
        print("[shutdown] all threads stopped")

    @staticmethod
    def _safe_print(tag, exc):
        """Print exception safely, avoiding UnicodeEncodeError on GBK consoles."""
        try:
            import traceback
            print("[" + tag + "] error: " + str(exc)[:200])
            traceback.print_exc()
        except Exception:
            print("[" + tag + "] error: (unable to print)")

    def _safe_update_position(self):
        try:
            self.update_overlay_position()
        except Exception as exc:
            self._safe_print("pos_timer", exc)

    def _safe_process_frame(self):
        try:
            self.process_frame()
        except Exception as exc:
            self._safe_print("frame_timer", exc)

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
            self.overlay.update_text("\u627e\u4e0d\u5230\u7a97\u53e3: " + self.target_window_title)
            return

        if not self.overlay.isVisible():
            self.overlay.update_position(rect)

        t_ocr_start = time.time()
        try:
            texts = self.ocr.extract_text(img)
        except Exception as exc:
            import traceback
            print("[frame] OCR crashed: " + str(exc)[:200])
            traceback.print_exc()
            return
        t_ocr = time.time() - t_ocr_start
        if not texts:
            print("[frame] OCR: no text found (" + str(round(t_ocr, 2)) + "s)")
            return

        combined_original_text = "".join(texts)  # CJK: no space between fragments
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

            self._worker_seq += 1
            tag = "translate-" + str(self._worker_seq)
            self.overlay.update_text("\u7ffb\u8bd1\u4e2d...", animate=False)

            def on_chunk(full_text):
                self.overlay.update_text(full_text, animate=False)

            def on_done(result, elapsed):
                self._translate_worker = None
                if result:
                    self.overlay.update_text(result)
                print("[translate] (" + str(round(elapsed, 2)) + "s) " + result)
                print("[frame] total=" + str(round(time.time() - t_start, 2)) + "s "
                      "(OCR=" + str(round(t_ocr, 2)) + "s + translate=" + str(round(elapsed, 2)) + "s)")

            worker = TranslateWorker(self.translator, combined_original_text, tag=tag)
            worker.chunk.connect(on_chunk)
            worker.finished_text.connect(on_done)

            def _on_finished():
                worker.deleteLater()
                if worker in self._worker_refs:
                    self._worker_refs.remove(worker)
                print("[" + tag + "] ref released")

            worker.finished.connect(_on_finished)
            self._worker_refs.append(worker)
            self._translate_worker = worker
            worker.start()
            print("[" + tag + "] started for: " + combined_original_text[:50])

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
