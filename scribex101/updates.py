"""New version notice: asks GitHub for the latest release. Sends nothing and downloads nothing."""
import json
import re
import threading
import urllib.request

from . import VERSION

REPOSITORY = "XSpettro101X/ScribeX101"
RELEASES_PAGE = "https://github.com/%s/releases/latest" % REPOSITORY
LINKS = {"url_report": "https://github.com/%s/issues" % REPOSITORY, "url_page": "https://github.com/%s" % REPOSITORY,
         "url_kofi": "https://ko-fi.com/xspettro101x"}


def _numbers(v):
    m = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", v or "")
    return tuple(map(int, m.groups())) if m else None


def latest(repository=REPOSITORY):
    """"0.8.1", or None if unknown."""
    try:
        r = urllib.request.Request("https://api.github.com/repos/%s/releases/latest" % repository,
                                   headers={"User-Agent": "ScribeX101", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(r, timeout=10) as f:
            n = _numbers(json.loads(f.read(1 << 20)).get("tag_name"))
        return n and "%d.%d.%d" % n
    except Exception:
        return None


def is_newer(v):
    return bool(_numbers(v)) and _numbers(v) > _numbers(VERSION)


def check(notify):
    """Calls notify(version) from another thread, only if there is a newer one."""
    def work():
        v = latest()
        if is_newer(v):
            try:
                notify(v)
            except RuntimeError:
                pass  # the window was closed in the meantime
    threading.Thread(target=work, daemon=True).start()
