import re

import numpy as np
from paddleocr import PaddleOCR


class GameOCR:
    def __init__(self, lang="en", min_confidence=0.75, min_length=2):
        self.ocr = PaddleOCR(use_angle_cls=False, lang=lang, show_log=False)
        self.min_confidence = min_confidence
        self.min_length = min_length

    @staticmethod
    def _is_noise(text):
        """Heuristic filter for OCR fragments like 'Iで. ı- HEK'.

        Passes real sentences (CJK or latin) and rejects short symbol-heavy
        fragments that PaddleOCR sometimes hallucinates off UI elements.
        """
        clean = text.strip()
        if not clean:
            return True
        cjk = re.findall(r"[぀-ヿ㐀-鿿豈-﫿]", clean)
        # A real latin word is 4+ consecutive letters; scattered junk like
        # "HEK" or "I" doesn't count.
        has_latin_word = bool(re.search(r"[A-Za-z]{4,}", clean))
        if len(cjk) < 2 and not has_latin_word:
            return True
        # Mostly symbols/punctuation with little CJK content -> junk.
        non_text = re.findall(
            r"[^A-Za-z0-9぀-ヿ㐀-鿿豈-﫿\s]", clean
        )
        if len(clean) > 3 and len(non_text) / len(clean) > 0.4:
            if len(cjk) < 4:
                return True
        return False

    def extract_text(self, image):
        """Extract text lines from a numpy image, noise-filtered."""
        if image is None:
            return []

        result = self.ocr.ocr(image, cls=False)

        extracted_texts = []
        if result and result[0]:
            for line in result[0]:
                text = line[1][0].strip()
                confidence = line[1][1]
                if confidence < self.min_confidence:
                    print("[ocr] skip low-conf (" + str(round(confidence, 2)) + "): " + text[:40])
                    continue
                if self._is_noise(text):
                    print("[ocr] skip noise: " + text[:40])
                    continue
                extracted_texts.append(text)
                print("[ocr] accept (" + str(round(confidence, 2)) + "): " + text[:60])

        return extracted_texts
