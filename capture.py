import pygetwindow as gw
import mss
import numpy as np
import cv2

class WindowCapture:
    def __init__(self, window_title_keyword):
        self.window_title_keyword = window_title_keyword
        self.sct = mss.mss()
        self.window = None
        self.find_window()

    def find_window(self):
        windows = gw.getWindowsWithTitle(self.window_title_keyword)
        # Filter out hidden windows
        windows = [w for w in windows if w.width > 0 and w.height > 0]
        if windows:
            self.window = windows[0]
            return True
        return False

    def get_window_rect(self):
        if not self.window:
            if not self.find_window():
                return None
        
        # Check if window is still valid/open
        try:
            if not self.window.isActive and self.window.width == 0:
                self.window = None
                return None
        except:
            self.window = None
            return None

        # Return bounds (left, top, width, height)
        return {
            "top": self.window.top,
            "left": self.window.left,
            "width": self.window.width,
            "height": self.window.height
        }

    def capture(self, crop_ratio=None):
        rect = self.get_window_rect()
        if not rect:
            return None, None
        
        capture_rect = rect.copy()
        
        # crop_ratio defines the region to capture: (left_ratio, top_ratio, width_ratio, height_ratio)
        # All values should be between 0.0 and 1.0. 
        if crop_ratio:
            lr, tr, wr, hr = crop_ratio
            capture_rect['left'] = rect['left'] + int(rect['width'] * lr)
            capture_rect['top'] = rect['top'] + int(rect['height'] * tr)
            capture_rect['width'] = int(rect['width'] * wr)
            capture_rect['height'] = int(rect['height'] * hr)

        # Capture the screen region
        screenshot = self.sct.grab(capture_rect)
        # Convert to numpy array (BGRA)
        img = np.array(screenshot)
        # Convert to BGR for standard OpenCV processing
        img_bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        return img_bgr, rect
