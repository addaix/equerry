"""Check what a change adds to this public repository with pubcheck, one file at a time.

``python scripts/privacy_scan.py [BASE]`` reads the lines added since ``BASE`` (default
``origin/main``) and, with ``--body FILE``, a PR body too, and passes each through
``pubcheck.check`` for this repository. Exit 0 when every text passes, 1 otherwise, with
one line per finding (never the text itself). Run by the lander locally, where pubcheck
also knows the private names a hosted runner cannot, and by the ``privacy`` workflow on
every pull request.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections import defaultdict

REPO = "addaix/equerry"
BODY = "(PR body)"
CHUNK = 60_000  # characters per check; pubcheck holds longer texts unchecked


def added_lines(base: str) -> dict[str, list[str]]:
    """The lines a diff from ``base`` adds, by file."""
    diff = subprocess.run(
        ["git", "diff", "--unified=0", "--no-color", f"{base}...HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout
    added: dict[str, list[str]] = defaultdict(list)
    path = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and path:
            added[path].append(line[1:])
    return dict(added)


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


def scan(texts: dict[str, list[str]], *, repo: str = REPO, attended: bool = False) -> list[str]:
    """One line per text that does not pass, naming where and which categories.

    Unattended (the default) holds a text when pubcheck's name registry is missing.
    ``attended`` is for a hosted runner, which has no registry: the generic detectors
    still run, and the lander's local run covers the names.
    """
    from pubcheck import check
    from pubcheck.detectors import DETECTORS

    problems = []
    for where, lines in sorted(texts.items()):
        # A file never notifies anyone, so @-words in it (decorators) are not mentions;
        # the PR body keeps pubcheck's default detectors, mentions included.
        detectors = None if where == BODY else DETECTORS
        for text in _chunks(lines):
            verdict = check(text, repo=repo, more=[where], unattended=not attended, public=True,
                            detectors=detectors, log=False)
            if verdict.exit_code:
                problems.append(f"{where}: {verdict.decision} {', '.join(verdict.categories)}")
    return problems


def main(argv=None) -> int:
    """Scan the added lines (and a PR body) and report; exit 1 on any finding."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("base", nargs="?", default="origin/main")
    parser.add_argument("--body", help="a file holding the PR body")
    parser.add_argument("--repo", default=REPO)
    parser.add_argument("--attended", action="store_true", help="on a runner without the name registry")
    args = parser.parse_args(argv)
    texts = added_lines(args.base)
    if args.body:
        texts[BODY] = open(args.body, encoding="utf-8").read().splitlines()
    problems = scan(texts, repo=args.repo, attended=args.attended)
    for line in problems:
        print(line)
    print(f"privacy scan: {len(texts)} texts, {len(problems)} not passing", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
