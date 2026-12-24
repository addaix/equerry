"""Keep a confidential project's folders and name inside its own team (see :mod:`equerry.walls.wall`).

The code is one file in a folder of its own because the hook runs it by its path, where Python
puts the file's folder first on the import path: beside ``equerry/types.py`` it would hide the
standard library's ``types``.
"""

from equerry.walls.wall import (  # noqa: F401
    CONFIG_ENV, SCHEMA, WALL_FILE, Wall, load, load_wall, main, neutralise, refusal, session_name,
)
