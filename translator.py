from deep_translator import GoogleTranslator

class TextTranslator:
    def __init__(self, target_lang='zh-CN', source_lang='auto', proxies=None):
        self.translator = GoogleTranslator(source=source_lang, target=target_lang, proxies=proxies)
        self.cache = {}

    def translate(self, text: str):
        if not text or not text.strip():
            return ""
            
        # Use cache to avoid redundant API calls
        if text in self.cache:
            return self.cache[text]
            
        try:
            translated = self.translator.translate(text)
            self.cache[text] = translated
            
            # Prevent cache from growing infinitely
            if len(self.cache) > 1000:
                self.cache.clear()
                
            return translated
        except Exception as e:
            print(f"Translation error: {e}")
            return text
