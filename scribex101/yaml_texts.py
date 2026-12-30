"""Texts of the OpenMW localisation files, l10n/<Context>/<locale>.yaml: a flat map of ICU messages.

Only the position and value of each scalar are read, so that the rest of the file is kept as it is.
"""
import re

_KEY = re.compile(r"""^("(?:\\.|[^"\\\r\n])*"|'(?:''|[^'\r\n])*'|[^\s#"'&*!|>%@`{}\[\],?-][^\r\n]*?)[ \t]*:(?=[ \t\r\n]|\Z)""", re.M)
_GAP = re.compile(r"[ \t]*(?:(?:#[^\r\n]*)?\r?\n(?:[ \t]*(?:#[^\r\n]*)?\r?\n)*[ \t]+)?")
_DOUBLE = re.compile(r'"((?:\\.|[^"\\])*)"', re.S)
_SINGLE = re.compile(r"'((?:''|[^'])*)'")
_BLOCK = re.compile(r"([|>])([+-]?)([1-9]?)([+-]?)[ \t]*(?:[ \t]#[^\r\n]*)?(?:\r?\n|\Z)")
_BLOCK_LINES = re.compile(r"(?:[ \t]*(?:\r?\n)|[ \t]+[^\r\n]*(?:\r?\n|\Z))*")
_PLAIN = re.compile(r"(?:[^\s#]|(?<=\S)#)(?:[^\s]|[ \t]+(?![\s#]|\Z))*(?:[ \t]*(?:\r?\n[ \t]*)+(?<=[ \t])(?![#\s])(?:[^\s]|[ \t]+(?![\s#]|\Z))+)*")
_FOLD = re.compile(r"[ \t]*((?:\r?\n[ \t]*)+)")
_ESCAPE = re.compile(r"\\(\r?\n[ \t]*|x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|.)|[ \t]*((?:\r?\n[ \t]*)+)", re.S)
_ESCAPES = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b", "N": "\x85",
            "_": "\xa0", "L": "\u2028", "P": "\u2029"}
_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ufeff]")
# In ICU messages an apostrophe right before a brace makes it literal text: "l'{name}" must be written "l''{name}".
_ELISION = re.compile(r"(?<=\w)'(?=\{\s*\w+\s*[,}])")
_DOUBLED = re.compile(r"(?<=\w)''(?=\{\s*\w+\s*[,}])")


def _breaks(s):
    n = s.count("\n")
    return "\n" * (n - 1) if n > 1 else " "


def _fold(s):
    return _FOLD.sub(lambda m: _breaks(m[1]), s)


def _unescape(m):
    if m[2]:
        return _breaks(m[2])
    c = m[1]
    if c[-1:] in "\n \t" and "\n" in c:
        return ""
    if len(c) > 1:
        n = int(c[1:], 16)
        return chr(n) if n < 0x110000 else "\ufffd"
    return _ESCAPES.get(c, c)


def _double(s):
    return _ESCAPE.sub(_unescape, s).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _block(style, digit, body):
    lines = body.replace("\r\n", "\n").split("\n")
    indent = int(digit) if digit else next((len(x) - len(x.lstrip(" ")) for x in lines if x.strip(" ")), 0)
    lines = [x[indent:] for x in lines]
    while lines and not lines[-1]:
        lines.pop()
    if style == "|":
        return "\n".join(lines)
    out, blank, previous = "", 0, None
    for x in lines:
        if not x:
            blank += 1
            continue
        if previous is None:
            out += "\n" * blank
        elif x[0] in " \t" or previous[0] in " \t":
            out += "\n" * (blank + 1)
        else:
            out += "\n" * blank or " "
        out, blank, previous = out + x, 0, x
    return out


def write(s):
    """A double-quoted scalar: the only style that can hold any text."""
    s = _ELISION.sub("''", s.replace("\r", "")).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return '"%s"' % _UNSAFE.sub(lambda m: "\\u%04X" % ord(m[0]), s)


def find(text):
    """[(start, end, key, text, write)] of the top-level scalars. Final line breaks are kept out of the text and written back."""
    out, i = [], 0
    while m := _KEY.search(text, i):
        key, i = m[1], m.end()
        key = _double(key[1:-1]) if key[0] == '"' else key[1:-1].replace("''", "'") if key[0] == "'" else key
        a = _GAP.match(text, i).end()
        c, tail = text[a:a + 1], ""
        if c in ('"', "'"):
            v = (_DOUBLE if c == '"' else _SINGLE).match(text, a)
            if not v or re.compile(r"[ \t]*:(?!\S)").match(text, v.end()):
                continue
            b, t = v.end(), _double(v[1]) if c == '"' else _fold(v[1]).replace("''", "'")
        elif c in ("|", ">") and (v := _BLOCK.match(text, a)):
            body = _BLOCK_LINES.match(text, v.end())
            t = _block(v[1], v[3], body[0])
            b = a + len(text[a:body.end()].rstrip())
            keep = v[2] or v[4]
            tail = "" if keep == "-" or not t else "\n"
        elif not c or c in "\r\n#&*!%@`{}[]," or re.match(r"[-?](?:\s|$)", text[a:a + 2]):
            continue
        else:
            v = _PLAIN.match(text, a)
            if not v or re.search(r":(?:\s|$)", v[0]):
                continue
            b, t = v.end(), _fold(v[0])
        i = b
        body = t.rstrip("\n")
        tail = tail or t[len(body):]
        out.append((a, b, key, _DOUBLED.sub("'", body), lambda s, tail=tail: write(s.rstrip("\r\n") + tail)))
    return out
