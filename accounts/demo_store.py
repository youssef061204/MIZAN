"""Gives each visitor to the public demo a private SQLite file.

Vercel may run several copies of the server and send one visitor to any of them. After each
change, the visitor's file is saved under a new version in a shared cache, and their cookie
names that version, so whichever copy answers next opens the right file. Demo mode only.
"""
import re
import shutil
import zlib
from base64 import b64decode, b64encode
from collections import OrderedDict
from http.cookies import SimpleCookie
from pathlib import Path
from secrets import token_hex
from tempfile import mkdtemp
from threading import Lock
from time import monotonic

COOKIE = "mizan_demo"
LIFETIME = 8 * 60 * 60
TOKEN = re.compile(r"([0-9a-f]{32})\.(\d{1,6})")
KEEP_FILES = 200
VISITS, WINDOW = 12, 15 * 60


class VisitorDatabases:
    def __init__(self, app, connection, template, cache=None, secure=False):
        self.app, self.connection, self.template, self.cache, self.secure = app, connection, Path(template), cache, secure
        self.folder = Path(mkdtemp(prefix="mizan-demo-"))
        self.lock = Lock()  # The connection's file changes per request, so requests take turns.
        self.recent = OrderedDict()
        self.starts = {}

    def path(self, key):
        return self.folder / f"{key}.sqlite3"

    def open(self, key):
        """Put the visitor's file in place, or a blank one if their demo has expired."""
        path = self.path(key)
        if key not in self.recent:
            saved = self.cache.get(key) if self.cache else None
            if saved:
                path.write_bytes(zlib.decompress(b64decode(saved)))
            else:
                shutil.copyfile(self.template, path)
        self.remember(key)
        return path

    def remember(self, key):
        self.recent[key] = True
        self.recent.move_to_end(key)
        while len(self.recent) > KEEP_FILES:
            self.path(self.recent.popitem(last=False)[0]).unlink(missing_ok=True)

    def too_many(self, address):
        now = monotonic()
        self.starts = {a: t for a, times in self.starts.items() if (t := [x for x in times if now - x < WINDOW])}
        times = self.starts.setdefault(address, [])
        times.append(now)
        return len(times) > VISITS

    def __call__(self, environ, start_response):
        found = TOKEN.fullmatch(self.cookie(environ))
        visitor, version = (found[1], int(found[2])) if found else (token_hex(16), 0)
        writing = environ["REQUEST_METHOD"] == "POST"
        with self.lock:
            if environ.get("PATH_INFO") == "/demo/" and writing and self.too_many(
                    environ.get("HTTP_X_REAL_IP") or environ.get("REMOTE_ADDR", "")):
                start_response("429 Too Many Requests", [("Content-Type", "text/plain; charset=utf-8"), ("Retry-After", str(WINDOW))])
                return ["Too many new demos from this address. Try again in 15 minutes.".encode()]
            before = self.open(f"{visitor}.{version}") if found else self.template
            key, path = f"{visitor}.{version + 1}", before
            if writing:
                path = self.path(key)
                shutil.copyfile(before, path)
            self.connection.close()
            self.connection.settings_dict["NAME"] = str(path)
            answer = []
            body = self.app(environ, lambda status, headers, exc_info=None: answer.append((status, headers)))
            try:
                content = [b"".join(body)]
            finally:
                getattr(body, "close", lambda: None)()
                self.connection.close()
            status, headers = answer[-1]
            if writing:
                self.remember(key)
                if self.cache:
                    self.cache.set(key, b64encode(zlib.compress(path.read_bytes())).decode(), {"ttl": LIFETIME})
                headers = [*headers, ("Set-Cookie", f"{COOKIE}={key}; Path=/; Max-Age={LIFETIME}; HttpOnly; SameSite=Lax"
                                                    + ("; Secure" if self.secure else ""))]
        start_response(status, headers)
        return content

    @staticmethod
    def cookie(environ):
        try:
            morsel = SimpleCookie(environ.get("HTTP_COOKIE", "")).get(COOKIE)
        except Exception:
            return ""
        return morsel.value if morsel else ""
