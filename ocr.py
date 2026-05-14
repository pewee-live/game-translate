from paddleocr import PaddleOCR
import numpy as np

class GameOCR:
    def __init__(self, lang='en'):
        # Initialize PaddleOCR. It will download the models on first run.
        self.ocr = PaddleOCR(use_angle_cls=False, lang=lang, show_log=False)

    def extract_text(self, image: np.ndarray):
        """
        Extracts text from a numpy image.
        Returns a list of strings (the extracted text lines).
        """
        if image is None:
            return []
            
        # Run OCR
        result = self.ocr.ocr(image, cls=False)
        
        extracted_texts = []
        if result and result[0]:
            # result[0] is a list of [box, (text, confidence)]
            for line in result[0]:
                text = line[1][0]
                confidence = line[1][1]
                if confidence > 0.6: # Filter low confidence noise
                    extracted_texts.append(text)
                    
        return extracted_texts
