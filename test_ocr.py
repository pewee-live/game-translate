import cv2
from paddleocr import PaddleOCR
import numpy as np

ocr = PaddleOCR(use_angle_cls=False, lang='en')
# Create a dummy image
img = np.zeros((100, 200, 3), dtype=np.uint8)
cv2.putText(img, 'Test', (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)

try:
    print("Calling ocr.ocr(img)...")
    res1 = ocr.ocr(img)
    print("res1 type:", type(res1))
    print("res1:", res1)
except Exception as e:
    print("ocr.ocr(img) failed:", e)

try:
    print("Calling ocr(img)...")
    res2 = ocr(img)
    print("res2 type:", type(res2))
    print("res2:", res2)
except Exception as e:
    print("ocr(img) failed:", e)
