"""The ``quadterm`` command."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from quadterm import __version__
from quadterm.config import (
    CONFIG_NAME,
    COPILOT,
    PANE_COUNT,
    ConfigError,
    PaneSpec,
    default_panes,
    find_config,
    folder,
    init_config,
    load_config,
)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="quadterm",
        description="Four live terminals in a grid. Each runs GitHub Copilot CLI, or your "
        "shell if it is not installed.",
        epilog="Inside quadterm, press Ctrl+B then ? for the keys.",
    )
    result.add_argument("--config", type=Path, help="use this file instead of quadterm.toml")
    every = result.add_mutually_exclusive_group()
    every.add_argument("--command", help="run COMMAND in all four panes")
    every.add_argument("--shell", action="store_true", help="run your shell in all four panes")
    every.add_argument("--copilot", action="store_true", help="run copilot in all four panes")
    result.add_argument(
        "--pane",
        action="append",
        default=[],
        metavar="N=COMMAND",
        help="run COMMAND in pane N (1-4); may be repeated",
    )
    result.add_argument("--cwd", metavar="DIR", help="open all four panes in DIR")
    result.add_argument(
        "--init-config",
        action="store_true",
        help="create a starter quadterm.toml in your user config folder, print its path and exit",
    )
    result.add_argument("--version", action="version", version=f"quadterm {__version__}")
    return result


def build_panes(args: argparse.Namespace) -> tuple[list[PaneSpec], Path | None]:
    """Panes from the config file, with command line choices applied on top."""
    path = args.config or find_config()
    panes = load_config(path) if path else default_panes()
    for pane in panes:
        if args.cwd:
            pane.cwd = folder(args.cwd, Path.cwd())
        if args.shell:
            pane.command = None
        elif args.copilot:
            pane.command = COPILOT
        elif args.command:
            pane.command = args.command
    for override in args.pane:
        number, separator, command = override.partition("=")
        valid = [str(n) for n in range(1, PANE_COUNT + 1)]
        if not separator or number not in valid or not command.strip():
            raise ConfigError(f"--pane wants N=COMMAND with N from 1 to 4, got {override!r}")
        panes[int(number) - 1].command = command.strip()
    return panes, path


def write_starter_config() -> int:
    try:
        path, created = init_config()
    except OSError as error:
        print(f"quadterm: {error}", file=sys.stderr)
        return 2
    print(f"{'Created' if created else 'Already there, left unchanged'}: {path}")
    local = Path.cwd() / CONFIG_NAME
    if local.is_file() and local.resolve() != path:
        print(f"Note: started from this folder, quadterm reads {local} instead.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.init_config:
        return write_starter_config()
    try:
        panes, path = build_panes(args)
    except ConfigError as error:
        print(f"quadterm: {error}", file=sys.stderr)
        return 2
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("quadterm: run me in an interactive terminal", file=sys.stderr)
        return 2

    from quadterm.app import QuadTerm

    app = QuadTerm(panes, config_label=str(path) if path else "")
    app.run()
    return app.return_code or 0
