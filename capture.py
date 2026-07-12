import ctypes

import cv2
import mss
import numpy as np

try:
    import win32gui
    import win32ui

    _HAS_WIN32 = True
except Exception:  # pywin32 not available -> degrade to mss + pygetwindow
    _HAS_WIN32 = False

# PrintWindow flag that also renders Direct3D/OpenGL content (Win 8.1+).
_PW_RENDERFULLCONTENT = 0x00000002


class WindowCapture:
    """Binds to a game window and captures its pixels.

    Strategy: capture the window off-screen via PrintWindow so the game can be
    partially occluded or in the background. If the title bar says the window is
    minimized, or PrintWindow yields a blank frame (protected/exclusive-fullscreen
    titles), we transparently fall back to an mss screen-region grab.
    """

    def __init__(self, window_title_keyword=None, hwnd=None):
        # If a handle was supplied directly (e.g. from the picker), bind to it
        # and skip the title search. Otherwise search by keyword.
        self.keyword = window_title_keyword or ""
        self.sct = mss.mss()
        self.hwnd = hwnd
        # Re-evaluated per window handle: a fresh bind always tries PrintWindow first.
        self._use_printwindow = _HAS_WIN32
        if hwnd is None:
            self.find_window()

    # ------------------------------------------------------------------ window
    def find_window(self):
        self._use_printwindow = _HAS_WIN32
        if not _HAS_WIN32:
            return self._find_window_pygetwindow()

        matches = []
        kw = self.keyword.lower()

        def _cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd)
            if title and kw in title.lower():
                matches.append((hwnd, title))
            return True

        try:
            win32gui.EnumWindows(_cb, None)
        except Exception:
            pass

        if not matches:
            self.hwnd = None
            return False

        # Prefer an exact-title match when several windows contain the keyword.
        exact = [m for m in matches if m[1].lower() == kw]
        self.hwnd = (exact or matches)[0][0]
        return True

    def _find_window_pygetwindow(self):
        import pygetwindow as gw

        wins = [
            w for w in gw.getWindowsWithTitle(self.keyword) if w.width > 0 and w.height > 0
        ]
        self.hwnd = wins[0] if wins else None
        return self.hwnd is not None

    def _hwnd_valid(self):
        if self.hwnd is None:
            return False
        if _HAS_WIN32:
            return bool(win32gui.IsWindow(self.hwnd))
        try:
            return self.hwnd.width > 0 and self.hwnd.height > 0
        except Exception:
            return False

    def get_window_rect(self):
        """Full window rect in screen coords, or None if unbound/minimized."""
        if not self._hwnd_valid():
            if not self.find_window():
                return None

        if _HAS_WIN32:
            try:
                if win32gui.IsIconic(self.hwnd):  # minimized -> nothing to show
                    return None
                l, t, r, b = win32gui.GetWindowRect(self.hwnd)
                w, h = r - l, b - t
                if w <= 0 or h <= 0:
                    return None
                return {"left": l, "top": t, "width": w, "height": h}
            except Exception:
                self.hwnd = None
                return None

        w = self.hwnd
        return {"left": w.left, "top": w.top, "width": w.width, "height": w.height}

    # ------------------------------------------------------------------ capture
    def _capture_printwindow(self, rect):
        w, h = rect["width"], rect["height"]
        hwnd_dc = win32gui.GetWindowDC(self.hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, w, h)
        save_dc.SelectObject(bitmap)

        ok = ctypes.windll.user32.PrintWindow(
            self.hwnd, save_dc.GetSafeHdc(), _PW_RENDERFULLCONTENT
        )

        info = bitmap.GetInfo()
        raw = bitmap.GetBitmapBits(True)
        try:
            img = np.frombuffer(raw, dtype=np.uint8).reshape(
                info["bmHeight"], info["bmWidth"], 4
            )
        except Exception:
            img = None

        win32gui.DeleteObject(bitmap.GetHandle())
        save_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(self.hwnd, hwnd_dc)

        if ok != 1 or img is None:
            return None
        if float(img.mean()) < 1.0:  # blank -> game rejects background capture
            return None
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

    def _capture_bitblt(self, rect):
        """Capture via BitBlt from the window DC. Sometimes works for apps
        that return blank from PrintWindow (e.g. some visual novel engines)."""
        w, h = rect["width"], rect["height"]
        try:
            hwnd_dc = win32gui.GetWindowDC(self.hwnd)
            mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
            save_dc = mfc_dc.CreateCompatibleDC()
            bitmap = win32ui.CreateBitmap()
            bitmap.CreateCompatibleBitmap(mfc_dc, w, h)
            save_dc.SelectObject(bitmap)
            # SRCCOPY(0x00CC0020) | CAPTUREBLT(0x40000000) to include layered content
            save_dc.BitBlt((0, 0), (w, h), mfc_dc, (0, 0), 0x00CC0020 | 0x40000000)
            info = bitmap.GetInfo()
            raw = bitmap.GetBitmapBits(True)
            img = np.frombuffer(raw, dtype=np.uint8).reshape(
                info["bmHeight"], info["bmWidth"], 4
            )
            win32gui.DeleteObject(bitmap.GetHandle())
            save_dc.DeleteDC()
            mfc_dc.DeleteDC()
            win32gui.ReleaseDC(self.hwnd, hwnd_dc)
            if float(img.mean()) < 1.0:
                return None
            return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        except Exception:
            return None

    def _capture_mss(self, rect):
        shot = self.sct.grab(rect)
        return cv2.cvtColor(np.array(shot), cv2.COLOR_BGRA2BGR)

    def capture(self, crop_ratio=None):
        """Return (cropped_bgr_image, full_window_rect).

        The image is cropped to crop_ratio for OCR; the rect is the full window
        geometry so the overlay can position itself at the bottom of the window.
        """
        rect = self.get_window_rect()
        if not rect:
            return None, None

        img = None
        method = ""
        if self._use_printwindow and _HAS_WIN32 and self.hwnd is not None:
            img = self._capture_printwindow(rect)
            method = "PrintWindow"
            if img is None:
                # Try BitBlt before giving up on window-level capture.
                img = self._capture_bitblt(rect)
                method = "BitBlt"
            if img is None:
                # Window-level capture exhausted; fall back to screen grab.
                self._use_printwindow = False
        if img is None:
            img = self._capture_mss(rect)
            method = "mss(screen)"
            if img is not None:
                print("[capture] WARNING: using screen capture. "
                      "Game window must be visible (not behind other windows).")
        if img is not None and method:
            print("[capture] method=" + method + " size=" + str(img.shape[1]) + "x" + str(img.shape[0]))

        if crop_ratio:
            lr, tr, wr, hr = crop_ratio
            x0 = int(rect["width"] * lr)
            y0 = int(rect["height"] * tr)
            cw = max(1, int(rect["width"] * wr))
            ch = max(1, int(rect["height"] * hr))
            img = img[y0 : y0 + ch, x0 : x0 + cw]

        return img, rect
