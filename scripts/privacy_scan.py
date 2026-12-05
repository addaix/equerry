"""Check what a change adds to this public repository with pubcheck, one file at a time.

``python scripts/privacy_scan.py [BASE] [--body FILE] [--no-registry]`` reads the lines added since ``BASE`` (default
``origin/main``) and, with ``--body FILE``, a PR body too, and passes each through
``pubcheck.check`` for this repository. Exit 0 when every text passes, 1 otherwise, with
one line per finding (never the text itself). Run by the lander locally, where pubcheck
also knows the private names a hosted runner cannot, and by the ``privacy`` workflow on
every pull request (``--no-registry``: a green check there covers the generic detectors,
not private names).
"""

from __future__ import annotations

import argparse
import subprocess
import sys

REPO = "addaix/equerry"
BODY = "(PR body)"
CHUNK = 60_000  # characters per check; pubcheck holds longer texts unchecked


def _git(*args: str) -> str:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args],
                          capture_output=True, text=True, check=True).stdout


BINARY = "\0binary"  # stands for a binary file's content: it cannot be read, so it does not pass


def added_lines(base: str) -> dict[str, list[str]]:
    """The lines a diff from ``base`` adds, by file (added and modified files, renames as adds).

    Each file is diffed on its own and only lines inside hunks are taken, so no added
    line can pass for a file header. A binary file maps to ``[BINARY]``.
    """
    rng = f"{base}...HEAD"
    names = _git("diff", "--name-only", "-z", "--no-renames", "--diff-filter=AM", rng).split("\0")
    added: dict[str, list[str]] = {}
    for path in filter(None, names):
        diff = _git("diff", "--unified=0", "--no-color", "--no-renames", rng, "--", path)
        lines, in_hunk = [], False
        for line in diff.splitlines():
            if line.startswith("@@"):
                in_hunk = True
            elif in_hunk and line.startswith("+"):
                lines.append(line[1:])
            elif not in_hunk and line.startswith("Binary files "):
                lines = [BINARY]
        if lines:
            added[path] = lines
    return added


def _chunks(lines: list[str]):
    chunk, size = [], 0
    for line in lines:
        if size + len(line) > CHUNK and chunk:
            yield "\n".join(chunk)
            chunk, size = [], 0
        chunk.append(line)
        size += len(line) + 1
    if chunk:
        yield "\n".join(chunk)


def scan(texts: dict[str, list[str]], *, repo: str = REPO, no_registry: bool = False) -> list[str]:
    """One line per text that does not pass, naming where and which categories.

    By default a missing name registry (pubcheck's list of private names) holds every
    text. ``no_registry`` is for a hosted runner, which has none: the generic detectors
    (paths, private references, credentials, mentions) still run, and only the lander's
    local run checks names.
    """
    from pubcheck import check

    problems = []
    for where, lines in sorted(texts.items()):
        if lines == [BINARY]:
            problems.append(f"{where}: binary, not scanned")
            continue
        if where.endswith(".py"):  # a decorator line is not a mention of anyone
            lines = [line for line in lines if not line.lstrip().startswith("@")]
        for text in _chunks(lines):
            verdict = check(text, repo=repo, more=[where], unattended=not no_registry, public=True,
                            log=False)
            if verdict.exit_code:
                problems.append(f"{where}: {verdict.decision} {', '.join(verdict.categories)}")
    return problems


def main(argv=None) -> int:
    """Scan the added lines (and a PR body) and report; exit 1 on any finding."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("base", nargs="?", default="origin/main")
    parser.add_argument("--body", help="a file holding the PR body")
    parser.add_argument("--repo", default=REPO)
    parser.add_argument("--no-registry", action="store_true",
                        help="on a hosted runner: generic detectors only, names unchecked")
    args = parser.parse_args(argv)
    texts = added_lines(args.base)
    if args.body:
        texts[BODY] = open(args.body, encoding="utf-8").read().splitlines()
    problems = scan(texts, repo=args.repo, no_registry=args.no_registry)
    for line in problems:
        print(line)
    print(f"privacy scan: {len(texts)} texts, {len(problems)} not passing", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
