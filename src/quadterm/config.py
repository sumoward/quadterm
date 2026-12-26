"""The quadterm.toml format and how each pane's command is chosen."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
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


class ConfigError(Exception):
    pass


@dataclass
class PaneSpec:
    name: str
    command: str | None = COPILOT
    """Command line run through the system shell; None means the user's shell."""
    cwd: str | None = None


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
    unknown = set(data) - {"pane"}
    if unknown:
        raise ConfigError(f"{path}: unknown setting {sorted(unknown)[0]!r}")
    entries = data.get("pane", [])
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ConfigError(f"{path}: panes are written as [[pane]] tables")
    if len(entries) > PANE_COUNT:
        raise ConfigError(f"{path}: at most {PANE_COUNT} [[pane]] entries, found {len(entries)}")
    panes = default_panes()
    for number, (pane, entry) in enumerate(zip(panes, entries), start=1):
        for key, value in entry.items():
            if key not in PANE_KEYS:
                raise ConfigError(f"{path}: pane {number}: unknown key {key!r}")
            if not isinstance(value, str):
                raise ConfigError(f"{path}: pane {number}: {key} must be a string")
        pane.name = entry.get("name") or pane.name
        pane.command = entry.get("command", "").strip() or COPILOT
        if entry.get("cwd"):
            cwd = Path(os.path.expandvars(entry["cwd"])).expanduser()
            pane.cwd = str(path.resolve().parent / cwd)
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
