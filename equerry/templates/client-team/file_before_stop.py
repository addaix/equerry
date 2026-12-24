#!/usr/bin/env python3
"""Stop hook: before the leader's turn ends, have what was said filed by the delivery manager.

Asks once per message from the principal, and only when the delivery manager was not called
since that message. It cannot tell whether anything was worth filing, so it asks the leader, who
can. Any error lets the turn end. Remove the entry in ``.claude/settings.json`` to switch it off.
"""

import json
import sys

TRACKER = "delivery-manager"
ASK = (
    "Before you stop: did anyone raise, agree, start, finish or drop something in this exchange? "
    "If so, have the delivery-manager agent file it now, then commit the lists. "
    "If not, stop now without adding anything to your answer."
)
#: Messages the harness writes in the user's place.
NOT_SAID = ("<task-notification", "<system-reminder", "<local-command", "<command-name", "[SYSTEM NOTIFICATION", "Stop hook feedback")
#: ... except when what they carry is a message from another session.
CARRIED = "<cross-session-message"


def _said(entry: dict) -> bool:
    """Is this transcript entry something a person (or another session) said?"""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    content = (entry.get("message") or {}).get("content")
    texts = [content] if isinstance(content, str) else [
        part.get("text", "") for part in content or [] if isinstance(part, dict) and part.get("type") == "text"]
    return any(text.strip() and (CARRIED in text or not text.lstrip().startswith(NOT_SAID)) for text in texts)


def _filed(entry: dict) -> bool:
    content = (entry.get("message") or {}).get("content")
    return isinstance(content, list) and any(
        isinstance(part, dict) and part.get("type") == "tool_use"
        and (part.get("input") or {}).get("subagent_type") == TRACKER for part in content)


def _asked(entry: dict) -> bool:
    return ASK in json.dumps(entry, ensure_ascii=False)


def must_ask(entries: list) -> bool:
    said = [i for i, entry in enumerate(entries) if _said(entry)]
    return bool(said) and not any(_filed(entry) or _asked(entry) for entry in entries[said[-1]:])


def main() -> None:
    call = json.load(sys.stdin)
    if call.get("stop_hook_active"):
        return  # asked already
    entries = []
    with open(call["transcript_path"], encoding="utf-8") as lines:
        for line in lines:
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
    if must_ask(entries):
        print(json.dumps({"decision": "block", "reason": ASK}))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"file_before_stop: {type(exc).__name__}", file=sys.stderr)
