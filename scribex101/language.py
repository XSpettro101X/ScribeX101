"""Languages: interface texts (locales/*.json) and mod languages, with the encoding each game expects."""
import json
import os

UI_LANGUAGES = {"en": "English", "it": "Italiano", "fr": "Français", "de": "Deutsch", "es": "Español",
                "pt": "Português (Brasil)", "pl": "Polski", "ru": "Русский", "zh": "简体中文", "ja": "日本語",
                "ar": "العربية"}
QT_LOCALES = {"pt": "pt_BR", "zh": "zh_CN"}

# code: (name, encoding in games without UTF-8, name in Skyrim file names)
MOD_LANGUAGES = {
    "en": ("English", "cp1252", "english"), "it": ("Italiano", "cp1252", "italian"),
    "fr": ("Français", "cp1252", "french"), "de": ("Deutsch", "cp1252", "german"),
    "es": ("Español", "cp1252", "spanish"), "esmx": ("Español (Latinoamérica)", "cp1252", "spanish"),
    "ptbr": ("Português (Brasil)", "cp1252", "portuguese"), "pl": ("Polski", "cp1250", "polish"),
    "ru": ("Русский", "cp1251", "russian"), "zhhans": ("简体中文", "utf-8", "chinese"),
    "zhhant": ("繁體中文", "utf-8", "chinese"), "ja": ("日本語", "utf-8", "japanese"),
    "ko": ("한국어", "utf-8", "korean"), "ar": ("العربية", "cp1256", "arabic"), "tr": ("Türkçe", "cp1254", "turkish"),
    "cs": ("Čeština", "cp1250", "czech"), "hu": ("Magyar", "cp1250", "hungarian"),
    "el": ("Ελληνικά", "cp1253", "greek"), "th": ("ไทย", "utf-8", "thai"), "sv": ("Svenska", "cp1252", "swedish"),
    "da": ("Dansk", "cp1252", "danish"), "no": ("Norsk", "cp1252", "norwegian"), "fi": ("Suomi", "cp1252", "finnish"),
}
# names of the OpenMW localisation files, where they differ from the code
LOCALES = {"esmx": "es_MX", "ptbr": "pt_BR", "zhhans": "zh_CN", "zhhant": "zh_TW"}
_texts = {}
current = "en"


def _load(code):
    if code not in _texts:
        with open(os.path.join(os.path.dirname(__file__), "locales", code + ".json"), encoding="utf-8") as f:
            _texts[code] = json.load(f)
    return _texts[code]


def set_current(code):
    global current
    current = code if code in UI_LANGUAGES else "en"


def T(key, **values):
    """The text in the interface language, or in English if missing."""
    t = _load(current).get(key) or _load("en")[key]
    return t.format(**values) if values else t


def type_name(rec_type):
    """"Weapons · WEAP", or just the code for rare types."""
    k = "ty_" + rec_type
    return "%s · %s" % (T(k), rec_type.strip("_")) if k in _load("en") else rec_type


def name(code):
    return MOD_LANGUAGES[code][0]


def from_windows(locale):
    """"pt_BR" -> "ptbr": the mod language closest to the Windows one, or None."""
    l, _, country = locale.lower().replace("-", "_").partition("_")
    if l == "zh":
        return "zhhant" if country[-2:] in ("tw", "hk") or "hant" in country else "zhhans"
    if l == "es":
        return "es" if country in ("", "es") else "esmx"
    l = {"pt": "ptbr", "nb": "no", "nn": "no"}.get(l, l)
    return l if l in MOD_LANGUAGES else None
