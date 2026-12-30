"""Translation helpers that touch neither files nor windows: match keys, rules, checks, search."""
import re
import xml.etree.ElementTree as ET
from collections import Counter
from difflib import SequenceMatcher

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# %Name and the like are the dialogue variables of Morrowind; after a digit the sign is a percentage.
# {name} is a value of the OpenMW messages; after a word, as in "one{lab}", it is a plural form.
# $[[KEY]] is the text of another key of Oblivion Remastered.
# between < > only what has no spaces, or has a "=", is a code: <mag>, <Alias=Player>, <font color='#fff'>; not <beeps loudly>
PLACEHOLDER = re.compile(r"</?[^<>\s]+/?>|<[^<>]*=[^<>]*>|&[-\w]+;|\[pagebreak\]|%\d*\.?\d*[sdif]\b|\{\d*\}|(?<!\w)\{[a-z_]\w*\}|\$\[\[[^\]]*\]\]|"
                         r"(?<![\d.,])%(?:PC(?:Name|Race|Class|Rank|CrimeLevel)|NextPCRank|Name|Race|Class|Faction|Rank|Cell)\b", re.I)
_EDGE = ".,;:!?… \t\r\n。！？、"
_VAR = re.compile(r"%VAR\d*%|\{x\d*\}", re.I)


def match_key(s, numbers=True):
    """The text without case, double spaces and outer punctuation, with placeholders for numbers."""
    s = " ".join(s.casefold().split()).strip(_EDGE)
    return NUMBER.sub("#", s) if numbers else s


def _tail(s):
    return s[len(s.rstrip(_EDGE)):]


def adapt(original, o, t):
    """Translation t of o, adapted to `original`, which differs in numbers or punctuation. None if not possible."""
    if original == o:
        return t
    a, b, c = NUMBER.findall(o), NUMBER.findall(original), NUMBER.findall(t)
    if a != b:
        if len(a) != len(b) or sorted(a) != sorted(c):
            return None
        changes = {}
        for x, y in zip(a, b):
            if changes.setdefault(x, y) != y:
                return None
        t = NUMBER.sub(lambda m: changes[m.group()], t)
    x, y, z = _tail(o), _tail(original), _tail(t)
    if x != y:
        if x != z:
            return None
        t = t[:len(t) - len(z)] + y
    if original.isupper() and not o.isupper():
        t = t.upper()
    return t


# ---- rules: "Scroll of {x}" -> "Pergamena di {x}"
def compile_rule(original, translation):
    """-> function(text, translate) that returns the translation or None. translate(part) translates what {x} stands for."""
    names = [m.group().lower() for m in _VAR.finditer(original)]
    if not names or sorted(set(names)) != sorted({m.group().lower() for m in _VAR.finditer(translation)}) or \
            len(set(names)) != len(names) or not _VAR.sub("", original).strip():
        raise ValueError
    pieces = _VAR.split(original)
    e = re.compile("(.+?)".join(map(re.escape, pieces[:-1])) + "(.+)" + re.escape(pieces[-1]), re.S)

    def use(text, translate):
        m = e.fullmatch(text)
        if not m:
            return None
        values = {}
        for n, p in zip(names, m.groups()):
            v = p if NUMBER.fullmatch(p) else translate(p)
            if v is None:
                return None
            values[n] = v
        return _VAR.sub(lambda k: values[k.group().lower()], translation)
    return use


# ---- glossary of the mod
class Glossary:
    """Names decided for a mod: [(original, translation)]. An empty translation means "keep as is".

    A term with a capital matches only as written; an all-lowercase one matches in any case."""

    def __init__(self, entries=()):
        self.by_term = {o.strip(): t.strip() for o, t in entries if o.strip()}
        self.entries = list(self.by_term.items())
        pieces = [("(?i:%s)" if o == o.lower() else "%s") % re.escape(o) for o in sorted(self.by_term, key=len, reverse=True)]
        self._e = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(pieces)) if pieces else None

    def __bool__(self):
        return bool(self.by_term)

    def find(self, text):
        """[(start, end, term, translation)] in order of appearance; the longer of two overlapping terms wins.

        Tags and placeholders are skipped: <Alias=Lighthouse> is not text to translate."""
        out = []
        tags = [m.span() for m in PLACEHOLDER.finditer(text)] if self._e else ()
        for m in self._e.finditer(text) if self._e else ():
            if any(m.start() < b and a < m.end() for a, b in tags):
                continue
            o = m.group() if m.group() in self.by_term else m.group().lower()
            t = self.by_term.get(o)
            if t is None:  # a few letters change length when lowercased
                continue
            t = t or m.group()
            if o == o.lower() and m.group()[:1].isupper():
                t = t[:1].upper() + t[1:]
            out.append((*m.span(), o, t))
        return out

    def exact(self, text):
        x = self.by_term.get(text)
        return None if x is None else x or text

    def missing(self, r):
        """[(term, translation)] that the original has and the translation lacks. Inflected words are accepted."""
        translation = r.translation.casefold()
        return list(dict.fromkeys((o, t) for _, _, o, t in self.find(r.original)
                                  if not (_is_named(t, translation) if self.by_term[o] else t.casefold() in translation)))


# ---- patterns learned from finished work
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
AMBIGUOUS = 2  # origin "this mod", but the mod has several translations for that text
FROM_PATTERN = 1  # origin "learned pattern" in auto_translate()
FROM_GLOSSARY = 3  # origin "glossary of the mod"
MIN_EXAMPLES = 3  # different examples needed for a pattern to count


class Patterns:
    """"{x} Extended Mag" -> "Caricatore maggiorato per {x}", learned from translated rows and the names they contain.

    A pattern counts if at least MIN_EXAMPLES different names show it and nearly all agree: where the translation varies
    (agreement, prepositions) it gives nothing instead of guessing."""

    def __init__(self, rows):
        self.known = {}
        for r in sorted((r for r in rows if r.translation and not r.script), key=lambda r: r.state):
            if len(r.original) <= 90 and "\n" not in r.original:
                self.known[r.original] = r.translation
        votes = {}
        for o, t in self.known.items():
            for a, b in self._cuts(o):
                x = self.known.get(o[a:b])
                if x is None:
                    continue
                k = t.casefold().find(x.casefold()) if len(t.casefold()) == len(t) else -1
                if k < 0 or t.casefold().count(x.casefold()) != 1 or not _whole_words(t, k, k + len(x)):
                    continue
                votes.setdefault((o[:a], o[b:]), {}).setdefault((t[:k], t[k + len(x):]), {})[o[a:b]] = t[k:k + 1] != x[:1]
        self.patterns = {}
        for k, v in votes.items():
            best = max(v, key=lambda c: len(v[c]))
            if best == k and any(c.isalpha() for c in "".join(k)):
                continue  # the fixed part is still in English: applying it would give a half-translated text
            if len(v[best]) >= MIN_EXAMPLES and len(v[best]) >= 0.8 * sum(map(len, v.values())):
                self.patterns[k] = (*best, 2 * sum(v[best].values()) > len(v[best]))

    @staticmethod
    def _cuts(o):
        """The whole-word parts of o, except the entire text."""
        p = [m.span() for m in _WORD.finditer(o)]
        if 2 <= len(p) <= 12:
            for i in range(len(p)):
                for j in range(i, len(p)):
                    if j - i + 1 < len(p):
                        yield p[i][0], p[j][1]

    def translate(self, text, lookup=None):
        """-> (translation, "original → translated" of the pattern) or None. The pattern with most fixed words wins."""
        if not self.patterns or len(text) > 90:
            return None
        for a, b in sorted(self._cuts(text), key=lambda q: q[1] - q[0]):
            s = self.patterns.get((text[:a], text[b:]))
            if not s:
                continue
            x = self.known.get(text[a:b]) or (lookup and lookup(text[a:b]))
            if x:
                head, tail, lowercase = s
                # a name left as is is a proper name: it keeps its capital
                if lowercase and not x[:2].isupper() and x.split()[0] != text[a:b].split()[0]:
                    x = x[:1].lower() + x[1:]
                return head + x + tail, "%s…%s → %s…%s" % (text[:a], text[b:], head, tail)
        return None


def _whole_words(t, a, b):
    return not (t[a - 1:a].isalnum() and a) and not t[b:b + 1].isalnum()


def auto_translate(rows, all_rows, db_lookup=None, rules=(), identical=True, progress=lambda x: None, patterns=False,
                   glossary=Glossary()):
    """{id(row): (translation, origin)} for what can be translated without help.

    In order: glossary, identical rows already translated in the mod, databases (db_lookup(text) -> (translation, origin)
    or None), rules [(original, translation)], whose variable parts are translated with the first two."""
    mod, varying = {}, set()
    for r in sorted((r for r in all_rows if r.translation and not r.script), key=lambda r: r.state):
        if mod.get(r.original, r.translation) != r.translation:
            varying.add(r.original)
        mod[r.original] = r.translation  # validated ones last, so that they win
    functions = []
    for o, t in rules:
        try:
            functions.append(compile_rule(o, t))
        except ValueError:
            pass

    def direct(s):
        if (x := glossary.exact(s)) is not None:
            return x, FROM_GLOSSARY
        if identical and s in mod:
            return mod[s], AMBIGUOUS if s in varying else ""
        return db_lookup(s) if db_lookup else None

    def piece(s):
        if (x := glossary.exact(s)) is not None:
            return x
        x = (mod[s], "") if s in mod else db_lookup(s) if db_lookup else None
        return x and x[0]

    learned = Patterns(all_rows) if patterns else None
    out, seen = {}, {}
    for n, r in enumerate(rows):
        if not n % 200:
            progress(n / len(rows))
        if r.script or not any(c.isalpha() for c in r.original):
            continue
        if r.original not in seen:
            x = direct(r.original)
            for f in functions if x is None else ():
                t = f(r.original, piece)
                if t is not None:
                    x = t, None
                    break
            if x is None and learned:
                t = learned.translate(r.original, piece)
                x = t and (t[0], FROM_PATTERN)
            seen[r.original] = x
        if seen[r.original]:
            out[id(r)] = seen[r.original]
    return out


def eet4_rules(path):
    """[(original, translation, enabled)] from an EET4 "Trads Autos" file (types 1 and 5)."""
    out = []
    for a in ET.parse(path).getroot().iter("AUTO"):
        o, t = a.findtext("ORIGINAL") or "", a.findtext("TRADUIT") or ""
        if _VAR.search(o) and _VAR.search(t):
            out.append((o, t, (a.findtext("ACTIVE") or "").lower() == "true"))
    return out


# ---- checks
def _starts_upper(s):
    c = next((c for c in s.lstrip("\"'«“‘(¿¡ ") if c.isalpha()), "")
    return None if not c or c.lower() == c.upper() else c.isupper()


def _edges(s):
    return s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):]


def _numbers(s):
    """The numbers of a text: 1,000 and 1.000 are the same, and order does not matter (dates get swapped)."""
    return Counter(re.sub(r"[.,](?=\d{3}(?!\d))", "", n).replace(",", ".") for n in NUMBER.findall(PLACEHOLDER.sub("", s)))


CHECKS = {
    "chk_tags": lambda r, _: sorted(PLACEHOLDER.findall(r.original)) != sorted(PLACEHOLDER.findall(r.translation)),
    "chk_numbers": lambda r, _: _numbers(r.original) != _numbers(r.translation),
    "chk_lines": lambda r, _: r.original.count("\n") != r.translation.count("\n"),
    "chk_end": lambda r, _: _final_mark(r.original) != _final_mark(r.translation),
    "chk_spaces": lambda r, _: _edges(r.original) != _edges(r.translation) or
    ("  " in r.translation and "  " not in r.original),
    "chk_case": lambda r, _: None not in (_starts_upper(r.original), _starts_upper(r.translation)) and
    _starts_upper(r.original) != _starts_upper(r.translation),
    "chk_same": lambda r, _: r.original == r.translation and any(c.isalpha() for c in r.original),
    "chk_glyphs": lambda r, g: bool(g) and not g.can_encode(r.translation),
}
_SAME_MARK = {"。": ".", "！": "!", "？": "?", "؟": "?", "…": "."}


def _final_mark(s):
    s = s.rstrip(" \t\r\n\"'»”’")
    c = _SAME_MARK.get(s[-1:], s[-1:])
    return c if c in tuple(".!?:") else ""


# ---- names: what a thing is called, and what dialogues and descriptions call it
_NEVER_NAMES = {"DIAL", "INFO", "GMST", "SCPT", "TES4"}


def inconsistent_names(rows):
    """{id(row): "Name → Translation"} for texts that mention something of the mod without its translated name.

    Only names of at least two capitalized words. Half of the words, even inflected, is enough: it is a hint."""
    names = {}
    for r in rows:
        if r.is_name and r.rec_type not in _NEVER_NAMES and r.translation not in ("", r.original) and not r.script:
            p = tuple(_WORD.findall(r.original))
            if 2 <= len(p) <= 6 and sum(x[:1].isupper() for x in p) >= 2:
                names.setdefault(p, {})[r.translation] = r.original
    lengths = sorted({len(p) for p in names}, reverse=True)
    out = {}
    for r in rows if names else ():
        if r.script or r.translation in ("", r.original) or r.is_name and r.rec_type not in _NEVER_NAMES:
            continue
        p = _WORD.findall(r.original)
        translation, i = None, 0
        while i < len(p):
            step = 1
            for n in lengths:
                translations = names.get(tuple(p[i:i + n]))
                if translations:
                    translation = translation or r.translation.casefold()
                    if not any(_is_named(t, translation) for t in translations):
                        out.setdefault(id(r), "%s → %s" % (next(iter(translations.values())), " / ".join(sorted(translations)[:3])))
                    step = n
                    break
            i += step
    return out


def _is_named(name, text):
    v = [x.casefold() for x in _WORD.findall(name) if len(x) > 3] or [name.casefold()]
    return 2 * sum(x[:max(4, len(x) - 2)] in text for x in v) >= len(v)


# ---- slips
_REPEATED = re.compile(r"\b([^\W\d_]{2,})[ \t]+\1\b", re.I)
# only articles, prepositions and the like: "grande grande" or "piano piano" are correct Italian
_REPEATABLE = {k: frozenset(v.split()) for k, v in {
    "it": "il lo la gli le un uno una di da in con su per tra fra che non del dello della dei degli delle al allo alla ai agli alle nel "
          "nella nei nelle dal dalla sul sulla ed ma se si sono come questo questa",
    "en": "the an of to in on at for from with and or is are was were it this you your be by as",
    "fr": "le la les un une de du des et ou que qui est dans pour par sur avec ce cette au aux pas",
    "de": "und oder ein eine einen mit von zu ist nicht im am auf für den dem des in wie auch",
    "pl": "na do nie to jest od za po ze we się oraz lub",
    "es": "el la los las un una de del en con por para que y es no se su al", "pt": "o os as um uma de do da dos das em no na com por para que se ao",
    "ru": "на не что из от по до за или как это для он она они мы вы"}.items()}
_SLIPS = {"it": [(re.compile(a), b) for a, b in (
    (r"\b([Pp]er|[Pp]oi|[Aa]ffin|[Bb]en|[Ff]in|[Gg]iac|[Aa]nzi|[Cc]os[iì]c|[Pp]erci[oò]c)ch(?:è|e')(?!\w)", r"\1ché"),
    (r"(?<![\w'’])E'(?=\s)", "È"), (r"(?<![\w'’])nè(?!\w)", "né"), (r"(?<![\w'’])sè(?!\w)", "sé"), (r"\bpò(?!\w)", "po'"),
    (r"\b([Qq])ual['’]è", r"\1ual è"), (r"\b([Uu])n['’](altro|uomo|amico|attimo|uovo|arco|oggetto|angolo)\b", r"\1n \2"),
    (r"\b([Qq])uì(?!\w)", r"\1ui"), (r"\b([Qq])uà(?!\w)", r"\1ua"), (r"\bstà(?!\w)", "sta"), (r"\bfà(?!\w)", "fa"),
    (r"\b([Pp])iu'", r"\1iù"), (r"\b([Pp])uo'", r"\1uò"), (r"\b([Gg])ia'", r"\1ià"), (r"\b([Cc])osi'", r"\1osì"),
    (r"\b([Cc])itta'", r"\1ittà"), (r"\b([Ss])ara'", r"\1arà"))]}


def fix_slips(r, language):
    """The translation without repeated words or common accent and apostrophe errors of the language."""
    repeatable = _REPEATABLE.get(language, ())
    t = _REPEATED.sub(lambda m: m.group(1) if m.group(1).casefold() in repeatable else m.group(), r.translation)
    for e, replacement in _SLIPS.get(language, ()):
        t = e.sub(replacement, t)
    return t


def missing_codes(original, translation):
    """Codes and numbers of the original missing in the translation, in order of appearance."""
    out = []
    for f in (PLACEHOLDER.findall, lambda s: NUMBER.findall(PLACEHOLDER.sub(" ", s))):
        c = Counter(f(translation))
        for x in f(original):
            if c[x]:
                c[x] -= 1
            else:
                out.append(x)
    return out


def what_changed(before, after):
    """"old → new": the words that differ between two versions of a text."""
    a, b = before.split(), after.split()
    pieces = [(" ".join(a[i:j]), " ".join(b[k:l])) for x, i, j, k, l in SequenceMatcher(None, a, b, False).get_opcodes()
              if x != "equal"]
    return "; ".join("%s → %s" % (x or "∅", y or "∅") for x, y in pieces)


def run_checks(rows, game=None, language="", glossary=Glossary()):
    """-> {check: [rows]} with only the checks that found something."""
    out, by_text = {}, {}
    for r in rows:
        if r.script or not r.translation:
            continue
        for k, f in CHECKS.items():
            if f(r, game):
                out.setdefault(k, []).append(r)
        if fix_slips(r, language) != r.translation:
            out.setdefault("chk_slips", []).append(r)
        if glossary and glossary.missing(r):
            out.setdefault("chk_glossary", []).append(r)
        by_text.setdefault(r.original, []).append(r)
    names = inconsistent_names(rows)
    if names:
        out["chk_names"] = [r for r in rows if id(r) in names]
    for v in by_text.values():
        if len(v) > 1 and len({r.translation for r in v}) > 1:
            out.setdefault("chk_differs", []).extend(v)
    return out


def match_edges(r):
    """The translation with outer spaces and punctuation matching the original."""
    a, b = _edges(r.original)
    t = r.translation.strip()
    if "  " not in r.original:
        t = re.sub(r"(?<=\S)  +(?=\S)", " ", t)
    x, y = _final_mark(r.original), _final_mark(t)
    if x != y and t[-1:] not in "\"'»”’" and r.original.strip()[-1:] not in "\"'»”’":
        t = (t[:-1] if y else t) + (x if t[-1:] != "…" else "")
    return a + t + b


# ---- search, with the EET4 filter syntax: ! = || &&
def make_filter(text):
    """-> function(*fields) -> bool. "a || b", "a && b", "!a" (does not contain), "=a" (equals)."""
    def term(v):
        v = v.strip()
        negated = v.startswith("!") and len(v) > 1
        v = v[1:].strip() if negated else v
        equal = v.startswith("=") and len(v) > 1
        v = (v[1:].strip() if equal else v).casefold()
        if equal:
            f = lambda c: any(v == x.casefold().strip() for x in c)
        else:
            f = lambda c: any(v in x.casefold() for x in c)
        return (lambda c: not f(c)) if negated else f
    alternatives = [[term(x) for x in g.split("&&") if x.strip()] for g in text.split("||") if g.strip()]
    return lambda *fields: not alternatives or any(all(f(fields) for f in g) for g in alternatives)
