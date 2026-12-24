"""``equerry kit <command>``: status, check, update, rollback, adopt, accept, decline, pause, resume, uninstall, build-release (and selfcheck, which the bootstrap runs).

Plain argparse and the standard library, so the same entry runs from a generation's own copy of
this package under ``python3 -I``. ``--home`` points every command at another home (tests,
fixtures); the default is the real one.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import state as st
from .adopt import run_adopt, run_uninstall
from .checks import run_checks
from .release import build_release, write_release
from .verify import sign_release
from .update import (DEFAULT_REF, DEFAULT_URL, accept, decline, optional_components, rollback, run_selfcheck,
                     run_update, running_generation, set_paused)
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


def _exit_code(command: str, status: str, home=None) -> int:
    """Nonzero when ``command`` failed, refused or rolled back. One exception: the ``update`` that a generation's
    own code runs while ``current`` is not ``last-good`` yet. Only the bootstrap starts that one, and it reads a
    nonzero exit as "try the updater before, then go back to ``last-good``". An updater that reached any outcome
    works (no network, a release it refused or undid itself), so it exits 0 and leaves what is live to the
    self-check. Once the two agree there is nothing to go back to, and a failure lets the updater before try."""
    lay = st.layout(home)
    unproven = st.link_generation(lay.current) != st.link_generation(lay.last_good)
    if command == "update" and running_generation() is not None and unproven:
        return 0
    return 1 if status in BAD_STATUSES else 0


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
        p.add_argument("--source", help="a checkout or unpacked tag (default: a clone of the channel, with its history)")
        p.add_argument("--url", default=None, help=f"the release repository (default: the saved one, else {DEFAULT_URL})")
        p.add_argument("--ref", default=None, help=f"the channel to follow (default: the saved one, else {DEFAULT_REF}); adopt saves it")
        p.add_argument("--block-mode", choices=BLOCK_MODES, default=None,
                       help="how the CLAUDE.md block is written (default: the saved choice, else import)")
        if name == "update":
            p.add_argument("--yes", action="store_true", help="apply an unsigned release (your own command)")
        else:
            p.add_argument("--allowed-signers", help="file of public keys that sign releases")
    for name in ("accept", "decline"):
        sub.add_parser(name, help=f"{name} a held release or item").add_argument("item")
    for name, text in (("rollback", "go back to the last good generation"), ("pause", "stop updates"),
                       ("resume", "resume updates"), ("uninstall", "put plain copies back and remove the kit's entries")):
        sub.add_parser(name, help=text)
    sub.add_parser("selfcheck", help="a new generation's first run of its own updater (run by the bootstrap)")
    build = sub.add_parser("build-release", help="build release.json for a checkout (printed, unless --write or --out)")
    build.add_argument("--source", default=".")
    build.add_argument("--write", action="store_true", help="write <source>/release.json (for the release ref)")
    build.add_argument("--out", help="write the manifest to this file instead")
    build.add_argument("--key", help="also sign it with this ssh key (release.json.sig, namespace equerry-kit)")
    return parser


def main(argv=None) -> int:
    """Run one command; the exit status is nonzero when it failed, refused or rolled back (see :func:`_exit_code`)."""
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except st.DamagedState as damaged:
        print(f"error: {damaged}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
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
        if not (args.write or args.out):
            print(json.dumps(build_release(args.source), indent=2, sort_keys=True))
            return 0
        manifest = write_release(args.source, out=args.out)
        print(manifest)
        if args.key:
            print(sign_release(manifest, Path(args.key)))
        return 0
    outcome = {
        "update": lambda: run_update(home=home, source=args.source, url=args.url, ref=args.ref, yes=args.yes,
                                     block_mode=args.block_mode),
        "adopt": lambda: run_adopt(home=home, source=args.source, url=args.url, ref=args.ref,
                                   block_mode=args.block_mode, allowed_signers=args.allowed_signers),
        "selfcheck": lambda: run_selfcheck(home=home),
        "rollback": lambda: rollback(home=home),
        "accept": lambda: accept(args.item, home=home),
        "decline": lambda: decline(args.item, home=home),
        "pause": lambda: set_paused(True, home=home),
        "resume": lambda: set_paused(False, home=home),
        "uninstall": lambda: run_uninstall(home=home),
    }[args.command]()
    print(f"{outcome.status}: {outcome.message}")
    return _exit_code(args.command, outcome.status, home)


def _status_text(report: dict) -> str:
    release = report["release"] or {}
    lines = [f"source {report['source']} ({report['channel']}): generation {report['current']}, "
             f"last good {report['last_good']}, release {release.get('version', 'none')}"
             + (", paused" if report["paused"] else "")]
    lines += [f"held: {st.safe_text(h['item'])} ({st.safe_text(str(h.get('reason') or ''), limit=160)})" for h in report["held"]]
    if any(h["item"].startswith("release:") for h in report["held"]):
        lines.append("a held release can be allowed with `equerry kit accept <version>`, or refused with `decline`")
    if (report["last_change"] or {}).get("action") == "available":
        lines.append("an unsigned release waits: `equerry kit update --yes` applies it")
    if report["last_change"]:
        lines.append(f"last change: {report['last_change']['action']} at {report['last_change']['ts']}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
