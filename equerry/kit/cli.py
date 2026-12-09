"""``equerry kit <command>``: status, check, update, rollback, adopt, accept, decline, pause, resume, uninstall, build-release.

Plain argparse and the standard library, so the same entry runs from a generation's own copy of
this package under ``python3 -I``. ``--home`` points every command at another home (tests,
fixtures); the default is the real one.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import state as st
from .adopt import run_adopt, run_uninstall
from .checks import run_checks
from .release import write_release
from .update import (DEFAULT_REF, DEFAULT_URL, accept, decline, optional_components, rollback, run_update,
                     set_paused)
from .regions import BLOCK_MODES

BAD_STATUSES = frozenset({"error", "refused", "rolled-back", "not-installed"})


def status_report(home=None) -> dict:
    """What is installed: the source, the generations, the release, the held items, the last ledger line."""
    lay = st.layout(home)
    state = st.load_state(lay)
    ledger = st.read_ledger(lay)
    return {"source": lay.source, "channel": state["channel"], "current": st.link_generation(lay.current),
            "last_good": st.link_generation(lay.last_good), "generations": st.generation_numbers(lay),
            "release": state.get("release"), "paused": state["paused"], "held": state["held"],
            "declined": state["declined"], "last_change": ledger[-1] if ledger else None}


def _check(home) -> list[str]:
    lay = st.layout(home)
    if st.link_generation(lay.current) is None:
        return ["nothing is adopted yet"]
    return run_checks(home=lay.home, base=lay.current, optional=optional_components(st.load_state(lay)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="equerry kit", description=__doc__.splitlines()[0])
    parser.add_argument("--home", help="act on this home folder instead of the real one")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="what is installed and held").add_argument("--json", action="store_true")
    sub.add_parser("check", help="run the probes on the live paths")
    for name, text in (("update", "apply the release found at the source"), ("adopt", "take over an existing install")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--source", help="a checkout or unpacked tag (default: a clone of the stable ref, with its history)")
        p.add_argument("--url", default=DEFAULT_URL)
        p.add_argument("--ref", default=DEFAULT_REF)
        p.add_argument("--block-mode", choices=BLOCK_MODES, default="import")
        if name == "update":
            p.add_argument("--yes", action="store_true", help="apply an unsigned release (your own command)")
        else:
            p.add_argument("--allowed-signers", help="file of public keys that sign releases")
    for name in ("accept", "decline"):
        sub.add_parser(name, help=f"{name} a held release or item").add_argument("item")
    for name, text in (("rollback", "go back to the last good generation"), ("pause", "stop updates"),
                       ("resume", "resume updates"), ("uninstall", "put plain copies back and remove the kit's entries")):
        sub.add_parser(name, help=text)
    build = sub.add_parser("build-release", help="write release.json for a checkout")
    build.add_argument("--source", default=".")
    build.add_argument("--out")
    return parser


def main(argv=None) -> int:
    """Run one command; the exit status is nonzero when it failed, refused or rolled back."""
    args = build_parser().parse_args(argv)
    home = args.home
    if args.command == "status":
        report = status_report(home)
        print(json.dumps(report, indent=2) if args.json else _status_text(report))
        return 0
    if args.command == "check":
        problems = _check(home)
        print("\n".join(problems) if problems else "healthy")
        return 1 if problems else 0
    if args.command == "build-release":
        print(write_release(args.source, out=args.out))
        return 0
    outcome = {
        "update": lambda: run_update(home=home, source=args.source, url=args.url, ref=args.ref, yes=args.yes,
                                     block_mode=args.block_mode),
        "adopt": lambda: run_adopt(home=home, source=args.source, url=args.url, ref=args.ref,
                                   block_mode=args.block_mode, allowed_signers=args.allowed_signers),
        "rollback": lambda: rollback(home=home),
        "accept": lambda: accept(args.item, home=home),
        "decline": lambda: decline(args.item, home=home),
        "pause": lambda: set_paused(True, home=home),
        "resume": lambda: set_paused(False, home=home),
        "uninstall": lambda: run_uninstall(home=home),
    }[args.command]()
    print(f"{outcome.status}: {outcome.message}")
    return 1 if outcome.status in BAD_STATUSES else 0


def _status_text(report: dict) -> str:
    release = report["release"] or {}
    lines = [f"source {report['source']} ({report['channel']}): generation {report['current']}, "
             f"last good {report['last_good']}, release {release.get('version', 'none')}"
             + (", paused" if report["paused"] else "")]
    lines += [f"held: {h['item']} ({h['reason']})" for h in report["held"]]
    if report["last_change"]:
        lines.append(f"last change: {report['last_change']['action']} at {report['last_change']['ts']}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
