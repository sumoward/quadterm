"""The quadterm.toml format and how each pane's command is chosen."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_config_dir

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

CONFIG_NAME = "quadterm.toml"
COPILOT = "copilot"
PANE_COUNT = 4
PANE_KEYS = ("name", "command", "cwd")

STARTER_CONFIG = """\
# quadterm settings. Remove the "#" at the start of a line to use it.
# In folders, ~ means your home folder. On Windows, put paths in 'single quotes'.

# Folder the panes open in (default: your home folder). Keep this above the first [[pane]].
# cwd = "~/projects"

# Panes fill the grid: top left, top right, bottom left, bottom right.
# Without a command a pane runs copilot, or your shell if copilot is not installed.
# A pane's own cwd wins over the one above.

[[pane]]
name = "pane 1"
# command = "copilot"
# cwd = "~/projects"

[[pane]]
name = "pane 2"
# command = "copilot"
# cwd = "~/projects"

[[pane]]
name = "pane 3"
# command = "copilot"
# cwd = "~/projects"

[[pane]]
name = "pane 4"
# command = "copilot"
# cwd = "~/projects"
"""


class ConfigError(Exception):
    pass


def home_folder() -> str:
    try:
        return str(Path.home())
    except RuntimeError:  # no HOME and no account entry to take it from
        return os.getcwd()


@dataclass
class PaneSpec:
    name: str
    command: str | None = COPILOT
    """Command line run through the system shell; None means the user's shell."""
    cwd: str = field(default_factory=home_folder)


@dataclass
class Launch:
    argv: list[str] | str
    """An argument list on POSIX, a full command line string on Windows."""
    label: str
    note: str = ""


def default_panes() -> list[PaneSpec]:
    return [PaneSpec(name=f"pane {n}") for n in range(1, PANE_COUNT + 1)]


def user_config_path() -> Path:
    return Path(user_config_dir("quadterm", appauthor=False, roaming=True)) / CONFIG_NAME


def folder(value: str, base: Path) -> str:
    """A cwd setting as a path: ~ and variables expanded, relative to ``base``."""
    return str(base / os.path.expanduser(os.path.expandvars(value)))


def init_config() -> tuple[Path, bool]:
    """Write the starter file to the user config folder unless one is already there."""
    path = user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as file:
            file.write(STARTER_CONFIG)
    except FileExistsError:
        created = False
    else:
        created = True
    # Microsoft Store Python redirects AppData; realpath gives the file an editor can open.
    return Path(os.path.realpath(path)), created


def find_config() -> Path | None:
    for path in (Path.cwd() / CONFIG_NAME, user_config_path()):
        if path.is_file():
            return path
    return None


def load_config(path: Path) -> list[PaneSpec]:
    """Read ``[[pane]]`` entries; panes not listed keep the defaults."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from error
    unknown = set(data) - {"pane", "cwd"}
    if unknown:
        raise ConfigError(f"{path}: unknown setting {sorted(unknown)[0]!r}")
    shared = data.get("cwd", "")
    if not isinstance(shared, str):
        raise ConfigError(f"{path}: cwd must be a string")
    entries = data.get("pane", [])
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ConfigError(f"{path}: panes are written as [[pane]] tables")
    if len(entries) > PANE_COUNT:
        raise ConfigError(f"{path}: at most {PANE_COUNT} [[pane]] entries, found {len(entries)}")
    panes = default_panes()
    base = path.resolve().parent
    if shared:
        for pane in panes:
            pane.cwd = folder(shared, base)
    for number, (pane, entry) in enumerate(zip(panes, entries), start=1):
        for key, value in entry.items():
            if key not in PANE_KEYS:
                raise ConfigError(f"{path}: pane {number}: unknown key {key!r}")
            if not isinstance(value, str):
                raise ConfigError(f"{path}: pane {number}: {key} must be a string")
        pane.name = entry.get("name") or pane.name
        pane.command = entry.get("command", "").strip() or COPILOT
        if entry.get("cwd"):
            pane.cwd = folder(entry["cwd"], base)
    return panes


def user_shell() -> str:
    if sys.platform == "win32":
        for name in ("pwsh", "powershell"):
            found = shutil.which(name)
            if found:
                return found
        return os.environ.get("COMSPEC") or "cmd.exe"
    for candidate in (os.environ.get("SHELL"), "/bin/bash"):
        if candidate and shutil.which(candidate):
            return candidate
    return "/bin/sh"


def resolve(spec: PaneSpec) -> Launch:
    command = spec.command
    note = ""
    if command == COPILOT and not shutil.which(COPILOT):
        command = None
        note = "copilot not installed"
    if command is None:
        shell = user_shell()
        label = Path(shell).stem
        if sys.platform == "win32":
            return Launch(f'"{shell}"', label, note)
        return Launch([shell], label, note)
    if sys.platform == "win32":
        comspec = os.environ.get("COMSPEC") or "cmd.exe"
        return Launch(f'"{comspec}" /d /s /c "{command}"', command, note)
    return Launch(["/bin/sh", "-c", command], command, note)
