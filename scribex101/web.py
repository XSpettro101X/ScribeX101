"""Online translation: DeepL with the user's key, or copy and paste with any site."""
import base64
import ctypes
import json
import re
import time
import urllib.error
import urllib.request

from .helpers import PLACEHOLDER
from .language import T

SOURCE_CODES = {"en": "EN", "ptbr": "PT", "esmx": "ES", "zhhans": "ZH", "zhhant": "ZH", "no": "NB"}
TARGET_CODES = {"en": "EN-US", "ptbr": "PT-BR", "esmx": "ES-419", "zhhans": "ZH-HANS", "zhhant": "ZH-HANT", "no": "NB"}
_X = re.compile(r'<x id="(\d+)"\s*/>|<x id="(\d+)">[^<]*</x>')


class WebError(ValueError):
    pass


def protect(s, glossary=None):
    """Tags, placeholders, line breaks and glossary terms become numbered XML elements. -> (xml, parts)

    A term sits already translated inside its element: DeepL leaves it alone but reads it, so the sentence agrees."""
    parts, out, i = [], [], 0
    esc = lambda x: x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    codes = [(*m.span(), m.group(), "") for m in re.finditer(PLACEHOLDER.pattern + r"|\r?\n", s, re.I)]
    terms = [(a, b, t, t) for a, b, _, t in glossary.find(s)] if glossary else []
    for a, b, actual, inner in sorted(codes + terms):
        out += [esc(s[i:a]), '<x id="%d">%s</x>' % (len(parts), esc(inner)) if inner else '<x id="%d"/>' % len(parts)]
        parts.append(actual)
        i = b
    return "".join(out) + esc(s[i:]), parts


def restore(s, parts):
    """The text with its tags, or None if one is missing or duplicated."""
    if sorted(int(a or b) for a, b in _X.findall(s)) != list(range(len(parts))):
        return None
    s = _X.sub(lambda m: "\0%s\0" % (m.group(1) or m.group(2)), s)
    s = s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")
    return re.sub("\0(\\d+)\0", lambda m: parts[int(m.group(1))], s)


class DeepL:
    PAUSE = (1, 3, 8)

    def __init__(self, key, base=None):
        self.key = key.strip()
        self.base = base or "https://api%s.deepl.com" % ("-free" if self.key.endswith(":fx") else "")

    def _call(self, path, data=None):
        for pause in (*self.PAUSE, None):
            r = urllib.request.Request(self.base + path, None if data is None else json.dumps(data).encode(),
                                       {"Authorization": "DeepL-Auth-Key " + self.key, "User-Agent": "ScribeX101",
                                        "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(r, timeout=40) as f:
                    return json.load(f)
            except urllib.error.HTTPError as e:
                if e.code == 403:
                    raise WebError(T("w_badkey")) from None
                if e.code == 456:
                    raise WebError(T("w_quota")) from None
                if e.code != 429 and e.code < 500 or pause is None:
                    raise WebError(T("w_error", x="HTTP %d" % e.code)) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if pause is None:
                    raise WebError(T("w_error", x=getattr(e, "reason", e))) from None
            time.sleep(pause)

    def usage(self):
        """(characters used, limit)"""
        d = self._call("/v2/usage")
        return d.get("character_count", 0), d.get("character_limit", 0)

    def translate(self, texts, source, target, progress=None, stop=lambda: False, glossary=None):
        """{text: translation}, without those that came back with broken tags. If interrupted, returns what it has."""
        out, batches, size = {}, [[]], 0
        for t in dict.fromkeys(texts):
            x = protect(t, glossary)
            if batches[-1] and (len(batches[-1]) == 40 or size + len(x[0]) > 9000):
                batches.append([])
                size = 0
            batches[-1].append((t, *x))
            size += len(x[0])
        for n, batch in enumerate(batches):
            if not batch or stop():
                break
            try:
                d = self._call("/v2/translate", {
                    "text": [x for _, x, _ in batch], "source_lang": SOURCE_CODES.get(source, source.upper()),
                    "target_lang": TARGET_CODES.get(target, target.upper()), "tag_handling": "xml", "ignore_tags": ["x"],
                    "preserve_formatting": True})
            except WebError as e:
                if out:  # do not lose what has already been paid for
                    e.partial = out
                raise
            for (t, _, parts), r in zip(batch, d["translations"]):
                x = restore(r["text"], parts)
                if x is not None and x.strip():
                    out[t] = x
            if progress:
                progress((n + 1) / len(batches))
        return out


# ---- the key, encrypted by Windows for the current user only
class _Blob(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name, data):
    a, b = _Blob(len(data), ctypes.create_string_buffer(data, len(data))), _Blob()
    if not getattr(ctypes.windll.crypt32, name)(ctypes.byref(a), None, None, None, None, 1, ctypes.byref(b)):
        return b""
    out = ctypes.string_at(b.p, b.n)
    ctypes.windll.kernel32.LocalFree(ctypes.cast(b.p, ctypes.c_void_p))
    return out


def encrypt_key(key):
    return base64.b64encode(_dpapi("CryptProtectData", key.encode())).decode() if key else ""


def decrypt_key(encrypted):
    try:
        return _dpapi("CryptUnprotectData", base64.b64decode(encrypted)).decode() if encrypted else ""
    except ValueError:
        return ""


# ---- copy and paste
def text_to_copy(texts):
    """Numbered texts: "[1] text". Inner line breaks become " ¶ "."""
    return "\n".join("[%d] %s" % (n + 1, re.sub(r"\r?\n", " ¶ ", t)) for n, t in enumerate(texts))


def parse_pasted(pasted, texts):
    """{text: translation} from what the site returned."""
    out = {}
    for m in re.finditer(r"^\s*[\[［【]\s*(\d+)\s*[\]］】][ \t]*(.*(?:\n(?!\s*[\[［【]\s*\d+\s*[\]］】]).*)*)", pasted.replace("\r", ""), re.M):
        n, t = int(m.group(1)) - 1, m.group(2).strip()
        if 0 <= n < len(texts) and t:
            t = re.sub(r"[ \n]*¶[ \n]*", "\n", " ".join(t.split("\n")) if "¶" in t or "\n" in t else t)
            out[texts[n]] = t.replace("\n", "\r\n") if "\r\n" in texts[n] else t
    return out
