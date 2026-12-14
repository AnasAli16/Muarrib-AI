"""Machine translation services: fast, no instructions, no glossary or context. The ⟦n⟧ codes in the
text are kept by most of them; a line that loses one fails (translator.restore) and stays untranslated."""
from __future__ import annotations

import re
import time
from urllib.parse import quote

from .base import Provider, ProviderError, RateLimited, lang


class MTProvider(Provider):
    group = "mt"

    def _many(self, texts: list[str], src: str, tgt: str) -> list[str | None]:
        """Translate a batch; by default one request per text."""
        return [self.call(lambda key, t=t: self._one(t, src, tgt, key)) for t in texts]

    def _one(self, text: str, src: str, tgt: str, key: str) -> str | None:
        raise NotImplementedError

    # The project's language codes as this service writes them ({"zh": "zh-CN"}), and the target
    # languages it has (None: all of the project's list)
    TGT: dict[str, str] = {}
    SRC: dict[str, str] = {}
    TARGETS: set[str] | None = None

    @classmethod
    def supports(cls, code: str) -> bool:
        return cls.TARGETS is None or (code or "ar").split("-")[0] in cls.TARGETS

    def translate_batch(self, texts, ctx, before=None, notes=None):
        src = lang(getattr(ctx, "source_lang", "en"), "auto")
        tgt = getattr(ctx, "target_lang", "ar") or "ar"
        if not self.supports(tgt):
            from .. import langs
            raise ProviderError(f"{self.name} لا يترجم إلى {langs.name(tgt)} ({tgt}). اختر محركاً آخر لهذا المشروع.")
        return self._many(list(texts), self.SRC.get(src, src), self.TGT.get(tgt, tgt))


class GoogleFree(MTProvider):
    """Google Translate's public web endpoint. Free, no key, lower quality, may rate-limit."""
    id = "google"
    name = "Google Translate"
    free_tier = "free"
    unofficial = True
    docs = "https://translate.google.com"
    URL = "https://translate.googleapis.com/translate_a/single"
    TGT = SRC = {"zh": "zh-CN", "ku": "ckb"}
    SEP = "⟦###⟧"
    NL = "⟦¶⟧"

    def _request(self, q: str, src: str, tgt: str) -> str:
        r = self.http("POST", self.URL, params={"client": "gtx", "sl": src, "tl": tgt, "dt": "t"}, data={"q": q})
        return "".join(seg[0] for seg in r.json()[0] if seg and seg[0])

    def _many(self, texts, src, tgt):
        """Many lines per request, separated by a marker; one by one if the separators don't survive."""
        q = f"\n{self.SEP}\n".join(t.replace("\n", f" {self.NL} ") for t in texts)
        parts = [p.strip() for p in self.call(lambda key: self._request(q, src, tgt)).split(self.SEP)]
        if len(parts) != len(texts):
            parts = [self.call(lambda key, t=t: self._request(t.replace("\n", f" {self.NL} "), src, tgt)) for t in texts]
        return [re.sub(r"\s*⟦\s*¶\s*⟧\s*", "\n", p) for p in parts]


class Lingva(MTProvider):
    id = "lingva"
    name = "Lingva Translate"
    free_tier = "free"
    docs = "https://github.com/thedaviddelta/lingva-translate#public-apis"
    fields = ("url",)
    url = "https://lingva.ml"
    defaults = {"batch_size": 20, "max_chars": 4000, "parallel": 1, "timeout": 30, "delay": 0.3}

    def _one(self, text, src, tgt, key):
        r = self.http("GET", f"{self.base}/api/v1/{src}/{tgt}/{quote(text, safe='')}")
        return r.json().get("translation")


class MyMemory(MTProvider):
    id = "mymemory"
    name = "MyMemory"
    free_tier = "free (daily limit)"
    docs = "https://mymemory.translated.net/doc/spec.php"
    fields = ("email",)
    URL = "https://api.mymemory.translated.net/get"
    defaults = {"batch_size": 10, "max_chars": 450, "parallel": 1, "timeout": 30, "delay": 0.5}

    def _one(self, text, src, tgt, key):
        params = {"q": text, "langpair": f"{lang(src)}|{tgt}"}
        if self.cfg.get("email"):
            params["de"] = self.cfg["email"]  # a higher daily limit
        if key:
            params["key"] = key
        data = self.http("GET", self.URL, params=params).json()
        status = int(data.get("responseStatus") or 200)
        if status == 429:
            raise RateLimited(f"{self.name}: انتهت الحصة اليومية")
        if status >= 400:
            raise ProviderError(f"{self.name}: {data.get('responseDetails') or status}")
        return (data.get("responseData") or {}).get("translatedText")


class LibreTranslate(MTProvider):
    id = "libretranslate"
    name = "LibreTranslate"
    needs_key = "optional"
    free_tier = "self-host free"
    docs = "https://docs.libretranslate.com/guides/api_usage/"
    fields = ("url",)
    url = "https://libretranslate.com"

    def _many(self, texts, src, tgt):
        def send(key):
            body = {"q": texts, "source": src, "target": tgt, "format": "text"}
            if key:
                body["api_key"] = key
            out = self.http("POST", f"{self.base}/translate", json=body).json().get("translatedText")
            if not isinstance(out, list) or len(out) != len(texts):
                raise ProviderError(f"{self.name}: رد غير متوقع")
            return out
        return self.call(send)


class DeepL(MTProvider):
    id = "deepl"
    name = "DeepL"
    needs_key = True
    free_tier = "free tier"
    docs = "https://developers.deepl.com/docs/api-reference/translate"
    defaults = {"batch_size": 50, "max_chars": 25000, "parallel": 1, "timeout": 60, "delay": 0.0}
    FREE, PRO = "https://api-free.deepl.com", "https://api.deepl.com"  # free keys end in ":fx"
    TGT = {"en": "EN-US", "pt": "PT-BR", "zh": "ZH-HANS", "no": "NB"}
    SRC = {"no": "NB"}
    TARGETS = {"ar", "bg", "cs", "da", "de", "el", "en", "es", "et", "fi", "fr", "he", "hu", "id", "it", "ja", "ko",
               "lt", "lv", "no", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv", "th", "tr", "uk", "vi", "zh"}

    def _many(self, texts, src, tgt):
        def send(key):
            host = self.FREE if key.endswith(":fx") else self.PRO
            body = {"text": texts, "target_lang": tgt.upper()}
            if src != "auto":
                body["source_lang"] = src.split("-")[0].upper()
            r = self.http("POST", f"{host}/v2/translate", json=body,
                          headers={"Authorization": f"DeepL-Auth-Key {key}"})
            return [t.get("text") for t in r.json().get("translations", [])]
        return self.call(send)


class Microsoft(MTProvider):
    id = "microsoft"
    name = "Microsoft Translator"
    needs_key = True
    free_tier = "free tier"
    docs = "https://learn.microsoft.com/azure/ai-services/translator/text-translation/reference/v3/translate"
    fields = ("region",)
    URL = "https://api.cognitive.microsofttranslator.com/translate"
    TGT = SRC = {"zh": "zh-Hans", "no": "nb", "sr": "sr-Cyrl", "ku": "ckb", "mn": "mn-Cyrl"}
    defaults = {"batch_size": 100, "max_chars": 45000, "parallel": 1, "timeout": 60, "delay": 0.0}

    def _many(self, texts, src, tgt):
        def send(key):
            params = {"api-version": "3.0", "to": tgt}
            if src != "auto":
                params["from"] = src
            headers = {"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/json"}
            if self.cfg.get("region"):
                headers["Ocp-Apim-Subscription-Region"] = self.cfg["region"]
            r = self.http("POST", self.URL, params=params, headers=headers, json=[{"Text": t} for t in texts])
            return [(x.get("translations") or [{}])[0].get("text") for x in r.json()]
        return self.call(send)


class Reverso(MTProvider):
    """Reverso's website endpoint: not a public API, may stop working."""
    id = "reverso"
    name = "Reverso"
    free_tier = "free"
    unofficial = True
    docs = "https://www.reverso.net/text-translation"
    URL = "https://api.reverso.net/translate/v1/translation"
    CODES = {"en": "eng", "ar": "ara", "fr": "fra", "de": "ger", "es": "spa", "it": "ita", "pt": "por", "ru": "rus",
             "ja": "jpn", "zh": "chi", "ko": "kor", "tr": "tur", "pl": "pol", "nl": "dut", "he": "heb", "uk": "ukr"}
    TARGETS = set(CODES)
    defaults = {"batch_size": 10, "max_chars": 2000, "parallel": 1, "timeout": 30, "delay": 0.5}

    def _one(self, text, src, tgt, key):
        body = {"format": "text", "from": self.CODES.get(lang(src), "eng"), "to": self.CODES[tgt],
                "input": text, "options": {"sentenceSplitter": False, "origin": "translation.web",
                                           "contextResults": False, "languageDetection": src == "auto"}}
        r = self.http("POST", self.URL, json=body, headers={"User-Agent": "Mozilla/5.0"})
        out = r.json().get("translation") or []
        time.sleep(0.2)
        return "".join(out) if isinstance(out, list) else str(out)


ALL = [GoogleFree, DeepL, Microsoft, LibreTranslate, Lingva, MyMemory, Reverso]
