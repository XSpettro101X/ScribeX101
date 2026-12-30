"""Mod text files translated like a plugin: MCM menus (.txt, config.json), FOMOD installers (.xml),
OpenMW localisation files (.yaml) and Oblivion Remastered strings for MagicLoader (.json).

They behave like `Plugin`: same rows, same build. Only texts are rewritten, the rest is kept byte for byte.
"""
import codecs
import json
import os
import re
import zlib
from xml.sax.saxutils import escape, unescape

from . import yaml_texts
from .games import Game
from .language import LOCALES, MOD_LANGUAGES, T
from .row import EMPTY, Row, hash_edid

TEXT_EXTENSIONS = (".txt", ".xml", ".json", ".yaml")
_LOCALE = re.compile(r"[a-z]{2,3}(?:[_-][A-Za-z]{2,4})*")
_MCM = re.compile(r"^(\$[^\t\r\n]+)(\t+)([^\r\n]*)", re.M)
_ENT = {"&quot;": '"', "&apos;": "'", "&#10;": "\n", "&#xA;": "\n", "&#13;": "\r"}
_XML = re.compile(r"(?P<skip><!--.*?-->)|<(?P<tag>installStep|group|plugin)\b[^>]*?\sname\s*=\s*(?P<q>[\"'])(?P<attr>.*?)(?P=q)"
                  r"|<(?P<el>moduleName|description|Name|Description)\b[^>/]*>(?P<cdata>\s*<!\[CDATA\[)?(?P<txt>.*?)"
                  r"(?(cdata)\]\]>\s*)</(?P=el)>", re.S)

_STR = r'"(?:\\.|[^"\\])*"'
_JSON = re.compile(r'"(?P<k>displayName|pageDisplayName|text|help)"\s*:\s*(?P<v>%s)|"options"\s*:\s*\[(?P<o>(?:\s|,|%s)*)\]' % (_STR, _STR))
_LOADER = re.compile(r'"(?:NewStrings|(?:AltarDynamicTexts|AltarStaticTexts|BookContent|Descriptions|FullNames|HardcodedContent|LogEntries'
                     r'|MissingEntries|ResponseTexts|ScriptContent)(?:_Edit)?)"\s*:\s*\{')
_LOADER_ENTRY = re.compile(r'(?:[\s,]|//[^\n]*|/\*.*?\*/)*(?P<k>%s)\s*:\s*(?P<v>%s)' % (_STR, _STR), re.S)
_REFERENCES = re.compile(r"(?:\s*\$\[\[[^\]]*\]\])+\s*")  # the text of another key


def _json(s):
    return json.dumps(s, ensure_ascii=False)[1:-1]


L10N_SUFFIX = "_l10n"


class TextFile:
    localized, masters = False, ()

    def __init__(self, path, languages=("en", "it")):
        self.path, self.name = os.path.abspath(path), os.path.basename(path)
        with open(path, "rb") as f:
            self.buf = b = f.read()
        self.crc = zlib.crc32(b) & 0xFFFFFFFF
        self.bom, self.encoding = next(((m, c) for m, c in ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"),
                                                           (codecs.BOM_UTF16_BE, "utf-16-be")) if b.startswith(m)), (b"", ""))
        if not self.encoding:
            m = re.match(rb"\s*<\?xml[^>]*encoding=[\"']([\w-]+)", b)
            self.encoding = m.group(1).decode() if m and m.group(1).lower() not in (b"utf-16", b"utf16") else "utf-8"
        try:
            self.text = b[len(self.bom):].decode(self.encoding)
        except (UnicodeDecodeError, LookupError):
            self.encoding = "cp1252"
            self.text = b.decode("cp1252", "replace")
        self.mcm, self.menu = path.lower().endswith(".txt"), path.lower().endswith(".json")
        self.l10n = path.lower().endswith(".yaml")
        self.loader = self.menu and bool(_LOADER.search(self.text))
        if (self.l10n or self.loader) and self.encoding == "cp1252":
            self.encoding = "utf-8"  # the only one OpenMW and MagicLoader read
        self.base_name = os.path.splitext(self.name)[0]
        if self.l10n:  # every mod has an "en.yaml": the folder tells them apart
            context = os.path.basename(os.path.dirname(self.path)) if _LOCALE.fullmatch(self.base_name) else self.base_name
            self.base_name = (context or self.base_name) + L10N_SUFFIX
        elif self.loader:  # named after the plugin, which has its own translation
            self.base_name += L10N_SUFFIX
        x = not self.mcm and not self.menu and not self.l10n
        self.game = Game("fomod" if x else "mcm", "FOMOD" if x else "L10N" if self.l10n else "OBR" if self.loader else "MCM", {}, True, "Fomod" if x else "MCM", False, tuple(languages))
        self._pieces = self._find()
        if not self._pieces:
            raise ValueError(T("e_notexts", name=self.name))

    def _find(self):
        """[(start, end, name, text, write)]"""
        if self.l10n:
            return yaml_texts.find(self.text)
        out = []
        if self.mcm:
            for m in _MCM.finditer(self.text):
                out.append((m.start(3), m.end(3), m.group(1), m.group(3), lambda s: s.replace("\r", "").replace("\n", "\\n")))
            return out
        if self.loader:
            for section in _LOADER.finditer(self.text):
                i = section.end()
                while m := _LOADER_ENTRY.match(self.text, i):
                    i, t = m.end(), json.loads(m["v"], strict=False)
                    if not _REFERENCES.fullmatch(t):
                        out.append((m.start("v") + 1, m.end("v") - 1, json.loads(m["k"], strict=False), t, _json))
            return out
        if self.menu:  # "$KEY" entries refer to the .txt file
            for m in _JSON.finditer(self.text):
                v = [(m["k"], *m.span("v"))] if m["k"] else [("options", m.start("o") + x.start(), m.start("o") + x.end())
                                                             for x in re.finditer(_STR, m["o"])]
                for name, a, b in v:
                    t = json.loads(self.text[a:b], strict=False)
                    if not t.startswith("$"):
                        out.append((a + 1, b - 1, name, t, _json))
            return out
        for m in _XML.finditer(self.text):
            if m["skip"]:
                continue
            if m["attr"] is not None:
                q = m["q"]
                out.append((*m.span("attr"), m["tag"], unescape(m["attr"], _ENT),
                            lambda s, q=q: escape(s, {q: "&quot;" if q == '"' else "&apos;", "\n": "&#10;", "\r": ""})))
            elif m["cdata"]:
                out.append((*m.span("txt"), m["el"], m["txt"], lambda s: s.replace("]]>", "]] >")))
            elif "<" not in m["txt"]:
                out.append((*m.span("txt"), m["el"], unescape(m["txt"], _ENT), escape))
        return out

    def rows(self, _=None):
        return [Row(self.game.name, n + 1, name, "TEXT", 1, t, "", EMPTY, 0, 0, hash=hash_edid(name))
                for n, (_, _, name, t, _) in enumerate(self._pieces) if t.strip()]

    def build(self, rows, progress=None):
        from .plugin import BuildResult
        res, by_key, out, i = BuildResult(), {}, [], 0
        for r in rows:
            by_key.setdefault((r.edid, r.original), []).append(r)
        used = set()
        for a, b, name, t, write in self._pieces:
            v = by_key.get((name, t))
            if not v:
                continue
            r = next((r for r in v if id(r) not in used), v[0])
            used.add(id(r))
            out += [self.text[i:a], write(r.translation)]
            i = b
            res.applied += 1
        names = {n for _, _, n, _, _ in self._pieces}
        for r in rows:
            if id(r) not in used:
                (res.mismatched if r.edid in names else res.not_found).append(r)
        s = "".join(out) + self.text[i:]
        try:
            res.data = self.bom + s.encode(self.encoding)
        except UnicodeEncodeError:  # the original was ANSI: letters of other languages need UTF-8
            res.data = codecs.BOM_UTF8 + re.sub(r"(<\?xml[^>]*encoding=[\"'])[\w-]+", r"\1utf-8", s, count=1).encode()
        return res

    def translated_name(self):
        """"Mod_en.txt" -> "Mod_it.txt": the game picks the file by the language in its name. "en.yaml" -> "it.yaml". A FOMOD keeps its own."""
        base, ext = os.path.splitext(self.name)
        if self.l10n:
            return (LOCALES.get(self.game.languages[1], self.game.languages[1]) if _LOCALE.fullmatch(base) else base) + ext
        source, target = (MOD_LANGUAGES[l] for l in self.game.languages)
        for old, new in ((source[2], target[2]), (self.game.languages[0], self.game.languages[1])):
            if self.mcm and base.lower().endswith("_" + old):
                x = base[-len(old):]
                return base[:-len(old)] + (new.upper() if x.isupper() else new) + ext
        return self.name
