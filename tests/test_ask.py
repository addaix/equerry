"""equerry.ask: the principal's secrets and yes, in a page on this computer only (addaix/equerry#145)."""

import http.client
import threading
import urllib.parse

import pytest

from equerry import ask as A


class Browser:
    """Plays the principal's browser: opens the one-time address, reads the form, posts the answer."""

    def __init__(self, answer, *, origin=True, host=None, token=True, tamper=None, length=None):
        self.answer, self.origin, self.host, self.token, self.tamper, self.length = answer, origin, host, token, tamper, length
        self.url = None
        self.pages = []
        self.headers = []

    def __call__(self, url):
        self.url = url
        threading.Thread(target=self.run, daemon=True).start()

    def request(self, method, path, body=None, headers=None):
        parts = urllib.parse.urlsplit(self.url)
        conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=5)
        conn.request(method, path, body=body, headers={"Host": self.host or parts.netloc, **(headers or {})})
        resp = conn.getresponse()
        page = resp.read().decode()
        self.pages.append((resp.status, page))
        self.headers.append(dict(resp.getheaders()))
        return resp, page

    def run(self):
        parts = urllib.parse.urlsplit(self.url)
        resp, form = self.request("GET", parts.path)
        if resp.status != 200:
            return
        fields = dict(urllib.parse.parse_qsl(_hidden(form)))
        if not self.token:
            fields.pop("_token", None)
        fields.update(self.answer)
        if self.tamper:
            self.tamper(fields)
        body = urllib.parse.urlencode(fields)
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if self.length is not None:
            headers["Content-Length"] = self.length
        if self.origin:
            headers["Origin"] = f"{parts.scheme}://{parts.netloc}" if self.origin is True else self.origin
        self.request("POST", "/answer", body=body, headers=headers)


def _hidden(form):
    import re

    return "&".join(f"{n}={urllib.parse.quote(v)}" for n, v in re.findall(r"type=hidden name=(\w+) value='([^']*)'", form))


def page(browser):
    return A.Page(open_browser=browser, say=lambda line: None)


def test_a_secret_comes_back_to_the_caller_and_never_appears_in_output(capsys):
    browser = Browser({"pw": "s3cret-value"})
    got = A.ask([A.Field("pw", "App password", secret=True)], title="Mailbox", transport=page(browser), timeout=5)
    assert got == {"pw": "s3cret-value"}
    out = capsys.readouterr()
    assert "s3cret" not in out.out + out.err
    assert "type=password" in browser.pages[0][1]
    assert not any("Set-Cookie" in h for h in browser.headers), "no cookie: it would reach every port on 127.0.0.1"


def test_a_saved_value_is_kept_on_an_empty_answer():
    browser = Browser({"pw": ""})
    got = A.ask([A.Field("pw", "App password", secret=True, saved=True)], title="t", transport=page(browser), timeout=5)
    assert got == {"pw": A.KEPT}
    assert "leave this empty to keep it" in browser.pages[0][1]


def test_a_required_field_left_empty_is_asked_again():
    browser = Browser({"phone": ""})
    assert A.ask([A.Field("phone", "Phone")], title="t", transport=page(browser), timeout=1) is None
    assert browser.pages[-1][0] == 400 and "Please fill in: Phone" in browser.pages[-1][1]


@pytest.mark.parametrize("kind", ["origin", "no-origin", "token", "host", "length"])
def test_an_answer_not_from_the_page_is_refused(kind):
    browser = Browser({"pw": "x"}, origin={"origin": "http://evil.example", "no-origin": None}.get(kind, True),
                      token=kind != "token", host="evil.example:80" if kind == "host" else None,
                      length="-1" if kind == "length" else None)
    assert A.ask([A.Field("pw", "P", secret=True)], title="t", transport=page(browser), timeout=1) is None
    assert browser.pages[-1][0] in (400, 403, 421)


def test_the_address_works_once_and_a_second_visit_says_so():
    seen = {}

    def opener(url):
        seen["url"] = url
        first = Browser({})
        first.url = url
        seen["first"] = first.request("GET", urllib.parse.urlsplit(url).path)
        seen["again"] = first.request("GET", urllib.parse.urlsplit(url).path)
    assert A.ask([A.Field("p", "P")], title="t", transport=page(opener), timeout=0.5) is None
    assert seen["first"][0].status == 200 and seen["again"][0].status == 403
    assert "already opened once" in seen["again"][1]


def test_a_late_answer_is_refused_and_nothing_is_kept():
    late = {}

    def opener(url):
        b = Browser({"p": "v"})
        b.url = url
        _, form = b.request("GET", urllib.parse.urlsplit(url).path)
        late["browser"], late["form"] = b, form
    assert A.ask([A.Field("p", "P")], title="t", transport=page(opener), timeout=0.3) is None
    # the server is gone: the late post cannot even connect, so nothing is saved
    import pytest as _p

    with _p.raises(OSError):
        b = late["browser"]
        fields = dict(urllib.parse.parse_qsl(_hidden(late["form"])), p="v")
        b.request("POST", "/answer", body=urllib.parse.urlencode(fields),
                  headers={"Origin": "http://" + urllib.parse.urlsplit(b.url).netloc,
                           "Content-Type": "application/x-www-form-urlencoded"})


def test_reserved_and_odd_field_names_are_refused():
    for name in ("_token", "a b", "x'y"):
        with pytest.raises(ValueError):
            A.ask([A.Field(name, "L")], title="t", transport=page(lambda url: None), timeout=0.1)


def test_a_yes_is_bound_to_the_exact_text():
    text = "To: buyer@example.org\n\nHello, the house is still for sale."
    browser = Browser({"decision": "yes"})
    approval = A.confirm(text, title="Send?", transport=page(browser), timeout=5)
    assert approval is not None and approval.via == "page"
    import hashlib

    assert approval.sha256 == hashlib.sha256(text.encode()).hexdigest() and approval.fingerprint == A.fingerprint(text)
    assert approval.nonce and approval.valid_for(text) and not approval.valid_for(text + " ")
    from datetime import datetime, timedelta, timezone

    assert not approval.valid_for(text, now=datetime.now(timezone.utc) + timedelta(seconds=A.APPROVAL_TTL + 5))
    shown = browser.pages[0][1]
    assert "still for sale" in shown and A.fingerprint(text) in shown


def test_a_changed_text_is_not_approved():
    browser = Browser({"decision": "yes"}, tamper=lambda f: f.update(sha256="0" * 64))
    assert A.confirm("the text", title="Send?", transport=page(browser), timeout=1) is None
    assert "changed" in browser.pages[-1][1]


def test_no_is_no():
    assert A.confirm("t", title="Send?", transport=page(Browser({"decision": "no"})), timeout=5) is None


def test_nobody_answers():
    assert A.ask([A.Field("p", "P")], title="t", transport=page(lambda url: None), timeout=0.2) is None


def test_the_terminal_form_keeps_a_saved_value_on_enter():
    t = A.Terminal(read=lambda p: "", read_secret=lambda p: "", is_tty=lambda: True)
    assert A.ask([A.Field("pw", "P", secret=True, saved=True)], title="t", transport=t) == {"pw": A.KEPT}
    with pytest.raises(RuntimeError):
        A.ask([A.Field("pw", "P")], title="t", transport=A.Terminal(is_tty=lambda: False))


def test_the_keychain_gets_the_value_on_stdin_never_in_arguments():
    calls = []

    class Done:
        returncode, stderr = 0, ""

    def run(args, **kw):
        calls.append((args, kw["input"]))
        return Done()
    A.to_keychain("casa-mail", "sale@example.org", 'pa"ss\\word', run=run)
    args, stdin = calls[0]
    assert args == ["security", "-i"] and "pa" not in " ".join(args)
    assert stdin == 'add-generic-password -U -s "casa-mail" -a "sale@example.org" -w "pa\\"ss\\\\word"\n'
    with pytest.raises(ValueError):
        A.to_keychain("s", "a", "two\nlines", run=run)


@pytest.mark.parametrize("trick", ["\u202e", "\u200b", "\U000E0041", "\x1b[8m", "\r"])
def test_text_that_can_look_other_than_it_is_is_refused(trick):
    with pytest.raises(ValueError, match="cannot see"):
        A.confirm(f"To: a@b.org\n\nPay {trick}100", title="Send?", transport=page(lambda url: None), timeout=0.1)


def test_an_address_in_mixed_alphabets_is_flagged_on_the_page():
    browser = Browser({"decision": "no"})
    A.confirm("To: bob@ex\u0430mple.org\n\nHello", title="Send?", transport=page(browser), timeout=5)
    assert "mix letters from different alphabets" in browser.pages[0][1] and "CYRILLIC" in browser.pages[0][1]


def test_the_terminal_shows_control_characters_as_codes(capsys):
    t = A.Terminal(read=lambda p: "no", is_tty=lambda: True)
    t.confirm("hello", title="T\x1b[8mhidden", intro="", timeout=1)
    assert "\x1b" not in capsys.readouterr().out


def test_the_secret_command_prints_only_an_outcome(monkeypatch, capsys):
    stored = {}
    real = A.Page
    monkeypatch.setattr(A, "Page", lambda: real(open_browser=Browser({"value": "hunter2-xyz"}), say=lambda line: None))
    monkeypatch.setattr(A, "keychain_has", lambda s, a: False)
    monkeypatch.setattr(A, "to_keychain", lambda s, a, v: stored.update({(s, a): v}))
    assert A.main(["secret", "--service", "svc", "--account", "acc", "--label", "Pw", "--timeout", "5"]) == 0
    assert capsys.readouterr().out.strip() == "saved in the Keychain" and stored == {("svc", "acc"): "hunter2-xyz"}


def test_there_is_no_shell_form_of_confirm():
    with pytest.raises(SystemExit):
        A.main(["confirm", "--file", "x"])
