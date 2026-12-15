"""Ask the principal for what only they may give, without the terminal and without the agent.

A principal who is not a developer should not have to paste lines into a terminal (addaix/equerry#145). A script
that needs a choice gets it from the agent, in the chat. A script that needs a secret (a password, an app password,
a private phone number, the words that must never be published) or the principal's own yes (sending an exact text)
asks here instead: a small page opened in the browser, served on this computer only, that takes one answer and
closes. The value goes back to the calling process, or straight into the macOS Keychain, and is never printed, so it
does not pass through the conversation with the agent.

    >>> from equerry.ask import Field, ask, confirm          # doctest: +SKIP
    >>> ask([Field("phone", "The sale WhatsApp number", secret=True)], title="House sale")   # doctest: +SKIP
    {'phone': '...'}
    >>> confirm("To: buyer@example.org\\n\\nHello ...", title="Send this e-mail?")         # doctest: +SKIP
    Approval(sha256='9f2c...', fingerprint='9f2c-41ab-07de', at='...', via='page', nonce='...', expires='...')

From a shell, for a secret (the agent may run it; the principal answers in the page):

    python -m equerry ask secret --service casa-mail --account sale@example.org --label "The mailbox's app password"

There is deliberately no shell form of ``confirm``: a yes is worth something only inside the program that sends,
started where the agent cannot change it, which calls :func:`confirm` and sends the approved text at once. An
approval written to a file by a command the agent started proves nothing the agent could not have written itself.

The page: bound to 127.0.0.1 on a random port, opened with macOS's own ``open`` (not a browser the environment
names); its address carries a one-time token, and the page that address serves holds a second random token that
the answer must carry, so the address works once and a second visit says so; no cookie (a cookie would reach every
other server on 127.0.0.1); every request's ``Host`` must be the loopback address (against DNS rebinding); every
answer must come from the page (``Origin``); nothing is logged; the server takes one answer, refuses a late one,
and stops at the timeout. A confirmation is bound to the SHA-256 of the exact text shown; text that can look other
than it is (invisible characters, direction overrides, control characters) is refused, and an address written with
letters from another alphabet is flagged on the page.

What this does not stop, to repeat where a project lists its own risks: any program running as the same user can
read the process list (the one-time address is briefly visible there), drive the browser (a browser extension,
computer use) and read a Keychain entry that ``/usr/bin/security`` stored. The page keeps secrets and the yes out of
the conversation with the agent; it is not a wall against a program that already runs as the principal.

Seams: ``transport`` (:class:`Page`, the default, or :class:`Terminal` for whoever prefers it) and, for secrets,
``store`` (:func:`to_keychain`, or any callable).
"""

from __future__ import annotations

import hashlib
import html
import http.server
import os
import secrets as _secrets
import subprocess
import sys
import threading
import webbrowser
from dataclasses import dataclass, field as _field
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional, Protocol, Sequence
from urllib.parse import parse_qs

__all__ = ["Field", "Approval", "Page", "Terminal", "ask", "confirm", "fingerprint", "hidden_characters",
           "mixed_alphabets", "to_keychain", "keychain_has", "open_in_browser", "main"]

DEFAULT_TIMEOUT = 15 * 60  # seconds: long enough to find the password, short enough not to linger
LOOPBACK = "127.0.0.1"
KEPT = None  # the answer for a field left empty whose value is already saved


@dataclass(frozen=True)
class Field:
    """One thing to ask. ``saved``: a value already exists, and leaving the field empty keeps it."""

    name: str
    label: str
    secret: bool = False
    saved: bool = False
    help: str = ""


@dataclass(frozen=True)
class Approval:
    """The principal's yes to one exact text: its SHA-256, the fingerprint they saw, when, and through what."""

    sha256: str
    fingerprint: str
    at: str
    via: str
    nonce: str = ""
    expires: str = ""

    def as_record(self) -> dict:
        return {"sha256": self.sha256, "fingerprint": self.fingerprint, "at": self.at, "via": self.via,
                "nonce": self.nonce, "expires": self.expires}

    def valid_for(self, text: str, *, now: Optional[datetime] = None) -> bool:
        """Whether this approval covers exactly ``text`` and has not expired. A gate also uses up its ``nonce``."""
        now = now or datetime.now(timezone.utc)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return _secrets.compare_digest(digest, self.sha256) and (not self.expires or now < _parse(self.expires))


def fingerprint(text: str) -> str:
    """Twelve hex characters of the text's SHA-256 in three groups, short enough to compare by eye.

    >>> fingerprint("hello")
    '2cf2-4dba-5fb0'
    """
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return "-".join(digest[i:i + 4] for i in range(0, 12, 4))


STAMP = "%Y-%m-%dT%H:%M:%SZ"
APPROVAL_TTL = 60 * 60  # seconds an approval stays valid: send now, not next week


def _now(delta: float = 0) -> str:
    from datetime import timedelta

    return (datetime.now(timezone.utc) + timedelta(seconds=delta)).strftime(STAMP)


def _parse(stamp: str) -> datetime:
    return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc)


# --- text that can look other than it is ----------------------------------------------------------------------------

def _hidden(c: str) -> bool:
    import unicodedata

    if c in "\n\t":
        return False
    return unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp") or 0xE0000 <= ord(c) <= 0xE007F


def hidden_characters(text: str) -> list[str]:
    r"""The characters of ``text`` a reader cannot see or that reorder what they see, as ``U+XXXX NAME``.

    >>> hidden_characters("pay\u202eeman") , hidden_characters("plain text\n")
    (['U+202E RIGHT-TO-LEFT OVERRIDE'], [])
    """
    import unicodedata

    return sorted({f"U+{ord(c):04X} {unicodedata.name(c, 'UNNAMED')}" for c in text if _hidden(c)})


def mixed_alphabets(text: str) -> list[str]:
    r"""Addresses and header lines written partly in letters outside ASCII (``exаmple.org`` with a Cyrillic ``а``).

    >>> mixed_alphabets("To: bob@ex\u0430mple.org\n\nBonjour, ça va")
    ['bob@exаmple.org (U+0430 CYRILLIC SMALL LETTER A)']
    """
    import re
    import unicodedata

    flagged = []
    header = re.compile(r"^(?:to|cc|bcc|from|reply-to|sender)\s*:", re.I)
    for line in text.splitlines():
        words = line.split() if header.match(line) else [w for w in line.split() if "@" in w or "://" in w or "www." in w]
        for word in words:
            odd = sorted({c for c in word if ord(c) > 127 and c.isalpha()})
            if odd:
                flagged.append(f"{word} (" + ", ".join(f"U+{ord(c):04X} {unicodedata.name(c, '?')}" for c in odd) + ")")
    return flagged


def _printable(text: str) -> str:
    """Text safe to print in a terminal: every hidden or control character shown as its code."""
    return "".join(f"<U+{ord(c):04X}>" if _hidden(c) else c for c in text)


class Transport(Protocol):
    def ask(self, fields: Sequence[Field], *, title: str, intro: str, timeout: float) -> Optional[dict]: ...

    def confirm(self, text: str, *, title: str, intro: str, timeout: float) -> Optional[bool]: ...


# --- the page -------------------------------------------------------------------------------------------------------

STYLE = """
body{font:18px/1.5 -apple-system,system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem;color:#1d1d1f}
h1{font-size:1.5rem}label{display:block;font-weight:600;margin-top:1.25rem}
input{font:inherit;width:100%;box-sizing:border-box;padding:.6rem;margin-top:.3rem;border:1px solid #888;border-radius:8px}
.hint{color:#555;font-size:.9rem;margin:.25rem 0 0}pre{white-space:pre-wrap;background:#f4f4f6;padding:1rem;
border-radius:8px;font-size:.95rem}.fp{font-family:ui-monospace,monospace;font-size:1.1rem}
button{font:inherit;padding:.7rem 1.4rem;margin:1.5rem .5rem 0 0;border-radius:8px;border:1px solid #333;cursor:pointer}
button.go{background:#1d1d1f;color:#fff}.warn{color:#a00}
"""
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
}


def _page(title: str, body: str) -> bytes:
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>{html.escape(title)}</title><style>{STYLE}</style><h1>{html.escape(title)}</h1>{body}").encode()


def _paragraphs(text: str) -> str:
    return "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())


@dataclass
class _Session:
    """One question's state, shared by the request handler and the waiting caller."""

    title: str
    intro: str
    form: str
    accept: Callable[[dict], Optional[str]]  # the posted fields -> None when accepted, else what to say
    token: str = _field(default_factory=lambda: _secrets.token_urlsafe(32))      # in the address, used once
    answer_token: str = _field(default_factory=lambda: _secrets.token_urlsafe(32))  # only in the page served once
    opened: bool = False
    closed: bool = False  # answered, or the caller stopped waiting
    answered: threading.Event = _field(default_factory=threading.Event)
    lock: threading.Lock = _field(default_factory=threading.Lock)


MAX_BODY = 64 * 1024


def _handler(session: _Session, port: int):
    hosts = {f"{LOOPBACK}:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts}

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "equerry-ask"
        sys_version = ""

        def log_message(self, *args) -> None:  # the address holds the token: log nothing
            pass

        def _send(self, status: int, body: bytes = b"", headers: Optional[dict] = None) -> None:
            self.send_response(status)
            for k, v in {**HEADERS, "Content-Type": "text/html; charset=utf-8", **(headers or {})}.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

        def _refuse(self, why: str, status: int = 403) -> None:
            self._send(status, _page("Not available", f"<p>{html.escape(why)}</p>"))

        def _host_ok(self) -> bool:
            return self.headers.get("Host", "") in hosts

        def do_GET(self) -> None:  # noqa: N802
            try:
                if not self._host_ok():
                    return self._refuse("Wrong address.", 421)
                if not _secrets.compare_digest(self.path.encode(), ("/" + session.token).encode()):
                    return self._refuse("Not found.", 404)
                with session.lock:
                    first = not session.opened and not session.closed
                    session.opened = True
                if not first:
                    return self._refuse("This page was already opened once. If that was not you, say so before going "
                                        "on: something else on this computer may have opened it.")
                hidden = f"<input type=hidden name=_token value='{session.answer_token}'>"
                self._send(200, _page(session.title, _paragraphs(session.intro) +
                                      f"<form method=post action=/answer>{hidden}{session.form}</form>"))
            except Exception:  # noqa: BLE001  (never a traceback on the terminal: it could quote what was posted)
                self.close_connection = True

        def do_POST(self) -> None:  # noqa: N802
            try:
                if not self._host_ok():
                    return self._refuse("Wrong address.", 421)
                if self.path != "/answer" or self.headers.get("Origin") not in origins:
                    return self._refuse("This answer did not come from the page.")
                raw = self.headers.get("Content-Length", "")
                if not raw.isdigit() or int(raw) > MAX_BODY:
                    return self._refuse("Bad request.", 400)
                body = self.rfile.read(int(raw))
                posted = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()}
                if not _secrets.compare_digest(posted.pop("_token", "").encode(), session.answer_token.encode()):
                    return self._refuse("This answer did not come from the page.")
                with session.lock:
                    if session.closed:
                        return self._refuse("Too late: this question was closed, and nothing was saved. Ask Claude "
                                            "to ask again.", 410)
                    problem = session.accept(posted)
                    if problem is None:
                        session.closed = True
                if problem is not None:
                    return self._send(400, _page(session.title, f"<p>{html.escape(problem)}</p>"
                                                 "<p>Go back and try again.</p>"))
                self._send(200, _page(session.title, "<p>Done. You can close this tab and go back to Claude.</p>"))
                session.answered.set()  # after the thank-you page went out
            except Exception:  # noqa: BLE001
                self.close_connection = True

    return Handler


def open_in_browser(url: str) -> None:
    """Open ``url`` with macOS's own ``open`` (a ``BROWSER`` variable cannot redirect it); elsewhere, the default."""
    if sys.platform == "darwin" and os.path.exists("/usr/bin/open"):
        subprocess.run(["/usr/bin/open", url], check=False, env={"PATH": "/usr/bin:/bin"})
    else:
        webbrowser.open(url)


class _QuietServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:  # no traceback on the terminal
        pass


@dataclass(frozen=True)
class Page:
    """Ask in a page served on this computer only. ``open_browser`` is the seam the tests drive."""

    open_browser: Callable[[str], object] = open_in_browser
    say: Callable[[str], object] = lambda line: print(line, file=sys.stderr)
    via = "page"

    def _serve(self, session: _Session, timeout: float) -> bool:
        server = _QuietServer((LOOPBACK, 0), None)  # type: ignore[arg-type]
        port = server.server_address[1]
        server.RequestHandlerClass = _handler(session, port)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            self.say(f"A page opened in the browser for: {session.title}. Waiting for the answer there.")
            self.open_browser(f"http://{LOOPBACK}:{port}/{session.token}")
            answered = session.answered.wait(timeout)
            with session.lock:
                if not answered and session.closed:  # accepted while the timeout fell: it counts
                    answered = True
                session.closed = True
            if answered:
                session.answered.wait(2)  # the thank-you page is being written
            return answered
        finally:
            server.shutdown()
            server.server_close()

    def ask(self, fields: Sequence[Field], *, title: str, intro: str, timeout: float) -> Optional[dict]:
        answers: dict = {}

        def control(f: Field) -> str:
            kind = "password" if f.secret else "text"
            hint = f.help + (" " if f.help else "") + ("Already saved: leave this empty to keep it." if f.saved else "")
            return (f"<label for='{f.name}'>{html.escape(f.label)}</label>"
                    f"<input id='{f.name}' name='{f.name}' type={kind} autocomplete=off>"
                    + (f"<p class=hint>{html.escape(hint)}</p>" if hint else ""))

        def accept(posted: dict) -> Optional[str]:
            missing = [f.label for f in fields if not posted.get(f.name, "").strip() and not f.saved]
            if missing:
                return "Please fill in: " + ", ".join(missing) + "."
            answers.update({f.name: (posted.get(f.name, "").strip() or KEPT) for f in fields})
            return None

        form = "".join(control(f) for f in fields) + "<button class=go type=submit>Save</button>"
        session = _Session(title=title, intro=intro, form=form, accept=accept)
        return dict(answers) if self._serve(session, timeout) else None

    def confirm(self, text: str, *, title: str, intro: str, timeout: float) -> Optional[bool]:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        decision: dict = {}

        def accept(posted: dict) -> Optional[str]:
            if not _secrets.compare_digest(posted.get("sha256", "").encode(), digest.encode()):
                return "The text changed after this page was made. Nothing was approved."
            if posted.get("decision") not in ("yes", "no"):
                return "Choose Yes or No."
            decision["yes"] = posted["decision"] == "yes"
            return None

        flagged = mixed_alphabets(text)
        warning = ("<p class=warn><strong>Check these addresses: they mix letters from different alphabets, so they "
                   "may not be what they look like.</strong></p><ul>"
                   + "".join(f"<li>{html.escape(w)}</li>" for w in flagged) + "</ul>") if flagged else ""
        form = (f"{warning}<pre>{html.escape(text)}</pre><p>Fingerprint: <span class=fp>{fingerprint(text)}</span></p>"
                f"<input type=hidden name=sha256 value='{digest}'>"
                "<button class=go type=submit name=decision value=yes>Yes</button>"
                "<button type=submit name=decision value=no>No</button>")
        session = _Session(title=title, intro=intro, form=form, accept=accept)
        return decision["yes"] if self._serve(session, timeout) else None


@dataclass(frozen=True)
class Terminal:
    """Ask in the terminal, for whoever prefers it. Refuses when there is no terminal to type in."""

    read: Callable[[str], str] = input
    read_secret: Optional[Callable[[str], str]] = None
    is_tty: Callable[[], bool] = lambda: sys.stdin.isatty()
    via = "terminal"

    def _secret(self, prompt: str) -> str:
        if self.read_secret is not None:
            return self.read_secret(prompt)
        import getpass

        return getpass.getpass(prompt)

    def ask(self, fields: Sequence[Field], *, title: str, intro: str, timeout: float) -> Optional[dict]:
        if not self.is_tty():
            raise RuntimeError("no terminal to type in: use the page")
        print(_printable(f"{title}\n{intro}".strip()))
        answers = {}
        for f in fields:
            prompt = _printable(f.label) + (" (already saved: Enter keeps it)" if f.saved else "") + ": "
            while True:
                value = (self._secret(prompt) if f.secret else self.read(prompt)).strip()
                if value or f.saved:
                    break
            answers[f.name] = value or KEPT
        return answers

    def confirm(self, text: str, *, title: str, intro: str, timeout: float) -> Optional[bool]:
        if not self.is_tty():
            raise RuntimeError("no terminal to type in: use the page")
        warnings = mixed_alphabets(text)
        print(_printable(f"{title}\n{intro}\n\n{text}\n\nFingerprint: {fingerprint(text)}".strip()))
        for w in warnings:
            print(f"Check this address, it mixes alphabets: {_printable(w)}")
        return self.read("Type yes to approve: ").strip().lower() == "yes"


# --- the two questions ----------------------------------------------------------------------------------------------

RESERVED = {"_token"}


def ask(fields: Iterable[Field], *, title: str, intro: str = "", transport: Optional[Transport] = None,
        timeout: float = DEFAULT_TIMEOUT) -> Optional[dict]:
    """The principal's answers, ``{name: value}`` (``None`` for a saved value they kept), or None at the timeout."""
    fields = list(fields)
    if len({f.name for f in fields}) != len(fields):
        raise ValueError("two fields share a name")
    if any(f.name in RESERVED or not f.name.isidentifier() for f in fields):
        raise ValueError(f"a field name must be a plain identifier, and not one of {sorted(RESERVED)}")
    return (transport or Page()).ask(fields, title=title, intro=intro, timeout=timeout)


def confirm(text: str, *, title: str, intro: str = "", transport: Optional[Transport] = None,
            timeout: float = DEFAULT_TIMEOUT) -> Optional[Approval]:
    """The principal's :class:`Approval` of exactly ``text``, or None (they said no, or did not answer in time).

    Call it from the program that sends, and send exactly ``text`` at once; :meth:`Approval.valid_for` checks a text
    against it, and its ``nonce`` lets a gate use it only once. Refuses text holding characters a reader cannot see.
    """
    hidden = hidden_characters(text)
    if hidden:
        raise ValueError("the text holds characters a reader cannot see or that reorder it: " + ", ".join(hidden))
    transport = transport or Page()
    yes = transport.confirm(text, title=title, intro=intro, timeout=timeout)
    if not yes:
        return None
    via = getattr(transport, "via", type(transport).__name__)
    return Approval(hashlib.sha256(text.encode("utf-8")).hexdigest(), fingerprint(text), _now(), via,
                    nonce=_secrets.token_urlsafe(16), expires=_now(APPROVAL_TTL))


def to_keychain(service: str, account: str, value: str, *, run: Callable = subprocess.run) -> None:
    """Store ``value`` in the macOS login Keychain (replacing any entry for ``service`` and ``account``).

    The value goes to ``security`` on its standard input, never in its arguments, which other programs could read."""
    def quoted(s: str) -> str:
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

    if any(c in part for part in (value, service, account) for c in "\n\r\0"):
        raise ValueError("a Keychain value, service or account cannot contain a line break or a NUL")
    command = f"add-generic-password -U -s {quoted(service)} -a {quoted(account)} -w {quoted(value)}\n"
    done = run(["security", "-i"], input=command, capture_output=True, text=True, check=False)
    if done.returncode != 0 or "error" in (done.stderr or "").lower():
        raise RuntimeError("the Keychain refused the entry (security exited with an error; the value is not shown)")


def keychain_has(service: str, account: str, *, run: Callable = subprocess.run) -> bool:
    """Whether the login Keychain holds an entry for ``service`` and ``account`` (its value is never read)."""
    try:
        done = run(["security", "find-generic-password", "-s", service, "-a", account],
                   capture_output=True, text=True, check=False)
    except OSError:
        return False
    return done.returncode == 0


# --- command line ---------------------------------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    """``python -m equerry ask secret ...``: prints only an outcome. (No shell form of confirm: see the module.)"""
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(prog="equerry ask", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="what", required=True)
    s = sub.add_parser("secret", help="ask for a secret in a local page and store it in the Keychain")
    s.add_argument("--service", required=True)
    s.add_argument("--account", required=True)
    s.add_argument("--label", required=True, help="what to ask for, in the principal's words")
    s.add_argument("--title", default="A private answer")
    s.add_argument("--intro", default="This page is on your computer only. What you type goes into your Mac's "
                                      "Keychain without passing through the chat with Claude.")
    for p in (s,):
        p.add_argument("--terminal", action="store_true", help="ask in this terminal instead of a page")
        p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    args = parser.parse_args(argv)
    transport = Terminal() if args.terminal else Page()

    if args.what == "secret":
        saved = keychain_has(args.service, args.account)
        answers = ask([Field("value", args.label, secret=True, saved=saved)], title=args.title, intro=args.intro,
                      transport=transport, timeout=args.timeout)
        if answers is None:
            print("no answer: nothing changed")
            return 1
        if answers["value"] is KEPT:
            print("kept: the saved entry is unchanged")
            return 0
        to_keychain(args.service, args.account, answers["value"])
        print("saved in the Keychain")
        return 0



if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
