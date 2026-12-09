"""equerry.kit: the safe-update installer for what a repository ships onto machines it does not operate.

Tool-owned files live in numbered generations behind one ``current`` link, so a switch is one
rename and so is going back; shared regions (a marked block in CLAUDE.md, entries in settings.json)
are written under a conffile rule; an update is verified, checked in a throwaway home, switched, health-checked and
rolled back on its own. See ``docs/kit.md``. The package imports nothing else from equerry, and
nothing but the standard library and ``dol.atomic``.
"""

from .adopt import run_adopt, run_uninstall
from .release import build_release, load_release, write_release
from .update import accept, decline, rollback, run_update, set_paused

__all__ = ["accept", "build_release", "decline", "load_release", "rollback", "run_adopt", "run_uninstall",
           "run_update", "set_paused", "write_release"]
