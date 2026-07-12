"""Translation provider abstraction layer.

Pick a backend via TRANSLATOR_PROVIDER in main.py:

    TRANSLATOR_PROVIDER = "mymemory"

Free, no key:
    google      - auto language detection; may get rate-limited / blocked
    mymemory    - 5000 words/day anonymous, good quality

Key-based (set TRANSLATOR_API_KEY):
    libre       - LibreTranslate, key#region not needed
    deepl       - DeepL free tier, 500k chars/month, high quality
    microsoft   - Azure, api_key format "KEY#REGION" e.g. "abc#eastus"
    yandex      - Yandex Translate
    papago      - Naver, api_key format "CLIENT_ID#SECRET", best for ko/ja
    llm         - OpenAI-compatible LLM. Set base_url, api_key, model via main.py

Unified language codes (ja, en, zh-CN, zh-TW, ko) are auto-mapped to each
backend's dialect, so callers only deal with one source/target pair.
"""

import httpx

from openai import OpenAI

from deep_translator import (
    GoogleTranslator,
    MyMemoryTranslator,
    DeeplTranslator,
    LibreTranslator,
    MicrosoftTranslator,
    YandexTranslator,
    PapagoTranslator,
)

# Map PaddleOCR lang codes -> unified translator source codes.
OCR_LANG_TO_SOURCE = {
    "japan": "ja",
    "en": "en",
    "ch": "zh-CN",
    "korean": "ko",
}

# Per-provider language dialect maps.
_MYM = {"ja": "japanese", "en": "english", "zh-CN": "chinese simplified", "zh-TW": "chinese traditional", "ko": "korean"}
_LIB = {"ja": "ja", "en": "en", "zh-CN": "zh", "zh-TW": "zh", "ko": "ko"}
_DEE = {"ja": "JA", "en": "EN", "zh-CN": "ZH", "zh-TW": "ZH", "ko": "KO"}
_MS = {"ja": "ja", "en": "en", "zh-CN": "zh-Hans", "zh-TW": "zh-Hant", "ko": "ko"}
_YAN = {"ja": "ja", "en": "en", "zh-CN": "zh", "zh-TW": "zh", "ko": "ko"}
# Papago uses standard codes directly; no remap needed.

# Human-readable language names for LLM prompts.
_LLM_LANG = {
    "ja": "Japanese",
    "en": "English",
    "zh-CN": "Simplified Chinese",
    "zh-TW": "Traditional Chinese",
    "ko": "Korean",
}

PROVIDER_INFO = {
    "google": ("free, auto-detect, no key (may get blocked)", False),
    "mymemory": ("free, no key, 5000 words/day", False),
    "libre": ("needs API key (libretranslate.com)", True),
    "deepl": ("needs API key, free tier 500k chars/month", True),
    "microsoft": ("needs API key, format KEY#REGION", True),
    "yandex": ("needs API key", True),
    "papago": ("needs API key, format CLIENT_ID#SECRET (best for ko/ja)", True),
    "llm": ("OpenAI-compatible LLM, needs base_url+api_key+model", True),
}


def _map(lang, table):
    return table.get(lang, lang)


class BaseProvider:
    name = "base"
    needs_api_key = False

    def __init__(self, source="auto", target="zh-CN", proxy=None, api_key=None, extra=None):
        self.source = source
        self.target = target
        self.proxy = proxy
        self.api_key = api_key
        self.extra = extra or {}

    def _proxies(self):
        if self.proxy:
            return {"http": self.proxy, "https": self.proxy}
        return None

    def translate(self, text):
        raise NotImplementedError


class GoogleProvider(BaseProvider):
    name = "google"

    def translate(self, text):
        t = GoogleTranslator(source="auto", target=self.target, proxies=self._proxies())
        return t.translate(text)


class MyMemoryProvider(BaseProvider):
    name = "mymemory"

    def translate(self, text):
        src = _map(self.source, _MYM)
        tgt = _map(self.target, _MYM)
        t = MyMemoryTranslator(source=src, target=tgt, proxies=self._proxies())
        return t.translate(text)


class LibreProvider(BaseProvider):
    name = "libre"
    needs_api_key = True

    def translate(self, text):
        src = _map(self.source, _LIB)
        tgt = _map(self.target, _LIB)
        t = LibreTranslator(
            source=src, target=tgt,
            base_url="https://libretranslate.com/",
            api_key=self.api_key,
        )
        return t.translate(text)


class DeepLProvider(BaseProvider):
    name = "deepl"
    needs_api_key = True

    def translate(self, text):
        src = _map(self.source, _DEE)
        tgt = _map(self.target, _DEE)
        t = DeeplTranslator(api_key=self.api_key, source=src, target=tgt, use_free_api=True)
        return t.translate(text)


class MicrosoftProvider(BaseProvider):
    name = "microsoft"
    needs_api_key = True

    def translate(self, text):
        # api_key format: "KEY#REGION"
        key, _, region = self.api_key.partition("#")
        src = _map(self.source, _MS)
        tgt = _map(self.target, _MS)
        t = MicrosoftTranslator(api_key=key, region=region, source=src, target=tgt)
        return t.translate(text)


class YandexProvider(BaseProvider):
    name = "yandex"
    needs_api_key = True

    def translate(self, text):
        src = _map(self.source, _YAN)
        tgt = _map(self.target, _YAN)
        t = YandexTranslator(api_key=self.api_key, source=src, target=tgt)
        return t.translate(text)


class PapagoProvider(BaseProvider):
    name = "papago"
    needs_api_key = True

    def translate(self, text):
        # api_key format: "CLIENT_ID#CLIENT_SECRET"
        cid, _, secret = self.api_key.partition("#")
        t = PapagoTranslator(
            source=self.source, target=self.target,
            papago_api_key=cid, secret_key=secret,
        )
        return t.translate(text)




class LLMProvider(BaseProvider):
    """Translation via any OpenAI-compatible chat completions API.

    Configure through extra = {"base_url": ..., "api_key": ..., "model": ...}.
    Works with OpenAI, DeepSeek, Moonshot, Groq, or local servers (Ollama/LM Studio).
    """

    name = "llm"
    needs_api_key = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._base_url = self.extra.get("base_url", "https://api.openai.com/v1")
        self._model = self.extra.get("model", "gpt-4o-mini")
        self._key = self.extra.get("api_key") or self.api_key
        self._temperature = self.extra.get("temperature", 0.3)
        self._client = None

    # Domains that are directly reachable from mainland China; no proxy needed.
    _DOMESTIC_DOMAINS = (
        "bigmodel.cn",      # Zhipu GLM
        "deepseek.com",     # DeepSeek
        "moonshot.cn",      # Kimi / Moonshot
        "dashscope.aliyuncs.com",  # Alibaba Qwen
        "baidubce.com",     # Baidu ERNIE
        "api.minimax.chat", # MiniMax
        "yi.01.ai",         # ZeroOne (01.AI)
        "spark-api.xf-yun.com",  # iFlytek
        "maas-api.cn-huabei-1.xf-yun.com",
        "api.lingyiwanwu.com",
        "open.volcengineapi.com",
    )
    _LOCAL_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0", "::1")

    def _should_use_proxy(self):
        """Skip proxy for domestic Chinese APIs and local servers."""
        if not self.proxy:
            return False
        url = self._base_url.lower()
        for h in self._LOCAL_HOSTS:
            if ("//" + h) in url or (":" + h + ":") in url:
                return False
        for d in self._DOMESTIC_DOMAINS:
            if d in url:
                return False
        return True

    def _get_client(self):
        # Lazy-init so a missing/invalid key only errors when actually called.
        if self._client is None:
            kwargs = {"base_url": self._base_url, "api_key": self._key}
            if self._should_use_proxy():
                print("[llm] using proxy for " + self._base_url)
                kwargs["http_client"] = httpx.Client(proxy=self.proxy)
            else:
                if self.proxy:
                    print("[llm] skipping proxy for domestic API: " + self._base_url)
            self._client = OpenAI(**kwargs)
        return self._client

    def translate(self, text):
        src_name = _LLM_LANG.get(self.source, self.source)
        tgt_name = _LLM_LANG.get(self.target, self.target)

        # Tight, instruction-following prompt: output only the translation so the
        # result can be displayed directly without post-processing.
        system = (
            "You are a professional game translator. "
            "Translate the user's text from " + src_name + " to " + tgt_name + ". "
            "Preserve the tone and style of game dialogue. "
            "Output ONLY the translated text, with no quotes, notes, or explanations."
        )

        resp = self._get_client().chat.completions.create(
            model=self._model,
            temperature=self._temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ],
        )
        result = resp.choices[0].message.content
        # Strip stray quotes / code fences some models add despite instructions.
        return result.strip().strip('"').strip("'").strip()

    def translate_stream(self, text, on_chunk=None):
        """Streaming translation. Yields incremental text; calls on_chunk(delta).

        Falls back to the regular (non-streaming) path if the API errors.
        Returns the full translated string.
        """
        src_name = _LLM_LANG.get(self.source, self.source)
        tgt_name = _LLM_LANG.get(self.target, self.target)
        system = (
            "You are a professional game translator. "
            "Translate the user's text from " + src_name + " to " + tgt_name + ". "
            "Preserve the tone and style of game dialogue. "
            "Output ONLY the translated text, with no quotes, notes, or explanations."
        )
        try:
            stream = self._get_client().chat.completions.create(
                model=self._model,
                temperature=self._temperature,
                stream=True,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": text},
                ],
            )
        except Exception as exc:
            print("[llm] stream init failed, falling back: " + str(exc)[:120])
            result = self.translate(text)
            if on_chunk and result:
                on_chunk(result)
            return result

        collected = ""
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                delta = chunk.choices[0].delta.content
                collected += delta
                if on_chunk:
                    on_chunk(delta)
        return collected.strip().strip('"').strip("'").strip()


PROVIDERS = {
    "google": GoogleProvider,
    "mymemory": MyMemoryProvider,
    "libre": LibreProvider,
    "deepl": DeepLProvider,
    "microsoft": MicrosoftProvider,
    "yandex": YandexProvider,
    "papago": PapagoProvider,
    "llm": LLMProvider,
}


class TextTranslator:
    """Caching wrapper that tries a chain of providers with fallback."""

    def __init__(self, providers):
        # providers: list of BaseProvider instances, tried in order.
        self.providers = providers
        self.cache = {}

    def translate(self, text):
        if not text or not text.strip():
            return ""
        if text in self.cache:
            return self.cache[text]
        for p in self.providers:
            try:
                result = p.translate(text)
                if result and result.strip():
                    self.cache[text] = result
                    if len(self.cache) > 1000:
                        self.cache.clear()
                    return result
            except Exception as exc:
                print("[" + p.name + "] translate failed: " + str(exc)[:160])
                continue
        # Every provider in the chain failed; return original text.
        return text

    def translate_stream(self, text, on_chunk=None):
        """Stream the translation if any provider supports it; else translate once.

        on_chunk(delta_text) is called with each incremental piece of output.
        Returns the full translated string.
        """
        if not text or not text.strip():
            return ""
        if text in self.cache:
            result = self.cache[text]
            if on_chunk:
                on_chunk(result)
            return result

        # Try providers that support streaming (currently only LLM).
        for p in self.providers:
            if hasattr(p, "translate_stream"):
                try:
                    result = p.translate_stream(text, on_chunk=on_chunk)
                    if result and result.strip():
                        self.cache[text] = result
                        if len(self.cache) > 1000:
                            self.cache.clear()
                        return result
                except Exception as exc:
                    print("[" + p.name + "] stream failed: " + str(exc)[:160])
                    continue
                break

        # No streaming provider succeeded; fall back to regular translate.
        result = self.translate(text)
        if on_chunk and result:
            on_chunk(result)
        return result


def create_translator(
    provider="mymemory",
    source_lang="ja",
    target_lang="zh-CN",
    api_key=None,
    fallbacks=None,
    proxy_url=None,
    llm_config=None,
):
    """Build a TextTranslator from a provider name plus an optional fallback chain.

    Parameters
    ----------
    provider : str       Primary provider key (see PROVIDER_INFO).
    source_lang : str    Unified source code: ja, en, zh-CN, zh-TW, ko, or "auto".
    target_lang : str    Unified target code, same set (minus "auto").
    api_key : str        Required for key-based providers. Format varies, see PROVIDER_INFO.
    fallbacks : list     Extra provider names to try when the primary fails.
    proxy_url : str      SOCKS/HTTP proxy URL, forwarded to providers that support it.
    llm_config : dict    For the "llm" provider: {"base_url", "api_key", "model"}.
                         Passed as extra to the provider instance.
    """
    chain = [provider] + (fallbacks or [])
    instances = []
    for name in chain:
        cls = PROVIDERS.get(name)
        if cls is None:
            print("[translator] unknown provider: " + name)
            continue
        # The LLM provider carries its own key/url/model in llm_config.
        if name == "llm":
            cfg = llm_config or {}
            if not cfg.get("api_key"):
                print("[translator] skipping llm (needs api_key in llm_config)")
                continue
            instances.append(
                cls(source=source_lang, target=target_lang, proxy=proxy_url,
                    api_key=cfg.get("api_key"), extra=cfg)
            )
            continue
        if cls.needs_api_key and not api_key:
            info = PROVIDER_INFO.get(name, ("", True))
            print("[translator] skipping " + name + " (needs API key): " + info[0])
            continue
        instances.append(
            cls(source=source_lang, target=target_lang, proxy=proxy_url,
                api_key=api_key)
        )
    if not instances:
        raise ValueError(
            "No usable translator provider. Check TRANSLATOR_PROVIDER / TRANSLATOR_API_KEY."
        )
    print("[translator] active providers: " + ", ".join(p.name for p in instances))
    return TextTranslator(instances)
