"""The 2x2 grid, the Ctrl+B command prefix and the status bar."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from textual import events
from textual.app import App, ComposeResult
from textual.containers import Grid
from textual.screen import ModalScreen
from textual.widgets import Static

from quadterm.config import PaneSpec
from quadterm.terminal import INK, PAPER, Terminal

if TYPE_CHECKING:
    from textual.driver import Driver

PREFIX = "ctrl+b"
CLARET = "#990f3d"
TEAL = "#0d7680"
SALMON = "#f9d3bd"
FRAME_RATE = 60

HINT = "Ctrl+B then  1-4 pane · arrows move · z zoom · r restart · b broadcast · ? help · q quit"
HELP = """\
Press Ctrl+B, then:

  1 2 3 4       go to a pane
  arrows        move between panes
  Tab / o       next pane
  z             zoom the pane, or back to the grid
  r             restart the pane
  b             broadcast: type into all four panes
  PageUp/Down   scroll the pane's history
  Ctrl+B        send Ctrl+B to the pane
  q             quit

The mouse selects a pane and scrolls it.
Hold Shift while dragging to select text in most terminals.

Press any key to close."""


class Help(ModalScreen):
    def compose(self) -> ComposeResult:
        yield Static(HELP, id="help", markup=False)

    def on_key(self, event: events.Key) -> None:
        event.stop()
        self.dismiss()

    def on_click(self) -> None:
        self.dismiss()


class QuadTerm(App, inherit_bindings=False):
    """``inherit_bindings`` is off so keys such as Ctrl+C and Ctrl+Q reach the panes."""

    ENABLE_COMMAND_PALETTE = False
    TITLE = "quadterm"
    CSS = f"""
    Screen {{ background: {INK}; color: {PAPER}; }}
    Grid {{ grid-size: 2 2; }}
    Grid.zoomed {{ grid-size: 1 1; }}
    Terminal {{
        height: 1fr;
        background: {INK};
        border: round {TEAL};
        border-title-color: {SALMON};
        border-subtitle-color: {TEAL};
    }}
    Terminal:focus {{
        border: heavy {CLARET};
        border-title-color: {PAPER};
        border-title-background: {CLARET};
        border-title-style: bold;
        border-subtitle-color: {SALMON};
    }}
    #status {{ dock: bottom; height: 1; background: {SALMON}; color: #33302e; padding: 0 1; }}
    #status.armed {{ background: {CLARET}; color: {PAPER}; text-style: bold; }}
    Help {{ align: center middle; background: {INK} 60%; }}
    #help {{
        width: 60; height: auto; max-height: 100%; padding: 1 2;
        background: {INK}; color: {PAPER}; border: round {SALMON};
    }}
    """

    def __init__(self, panes: list[PaneSpec], config_label: str = "") -> None:
        super().__init__()
        self.panes = panes
        self.config_label = config_label
        self.prefix = False
        self.broadcast = False
        self._active: Terminal | None = None

    def get_driver_class(self) -> type[Driver]:
        driver_class = super().get_driver_class()
        if sys.platform == "win32":
            from textual.drivers.windows_driver import WindowsDriver

            from quadterm.windows_driver import QuadTermWindowsDriver

            if driver_class is WindowsDriver:
                return QuadTermWindowsDriver
        return driver_class

    def compose(self) -> ComposeResult:
        with Grid():
            for number, spec in enumerate(self.panes, start=1):
                yield Terminal(number, spec)
        yield Static(id="status", markup=False)

    def on_mount(self) -> None:
        self.terminals = list(self.query(Terminal))
        self._active = self.terminals[0]
        self._active.focus()
        self._update_status()
        self.set_interval(1 / FRAME_RATE, self._poll)

    def on_unmount(self) -> None:
        for terminal in getattr(self, "terminals", []):
            terminal.stop()

    def _poll(self) -> None:
        for terminal in self.terminals:
            terminal.poll()

    @property
    def active(self) -> Terminal:
        if isinstance(self.focused, Terminal):
            self._active = self.focused
        return self._active

    @property
    def zoomed(self) -> bool:
        return self.query_one(Grid).has_class("zoomed")

    def _update_status(self) -> None:
        status = self.query_one("#status", Static)
        status.set_class(self.prefix, "armed")
        if self.prefix:
            text = "Ctrl+B …  press a command key (? for help, Esc to cancel)"
        else:
            flags = [
                word for word, on in (("BROADCAST", self.broadcast), ("ZOOM", self.zoomed)) if on
            ]
            parts = [" ".join(flags), HINT, self.config_label]
            text = "   ".join(part for part in parts if part)
        status.update(text)

    def _show(self, terminal: Terminal) -> None:
        for other in self.terminals:
            other.display = not self.zoomed or other is terminal
        self._active = terminal
        terminal.focus()

    def on_descendant_focus(self) -> None:
        if self.is_mounted and isinstance(self.focused, Terminal):
            self._active = self.focused

    def on_terminal_typed(self, message: Terminal.Typed) -> None:
        key, character, terminal = message.key, message.character, message.terminal
        if self.prefix:
            self.prefix = False
            self._command(key, character, terminal)
            self._update_status()
        elif key == PREFIX:
            self.prefix = True
            self._update_status()
        else:
            targets = self.terminals if self.broadcast else [terminal]
            if key == "enter" and terminal.status is not None:
                terminal.restart()
                targets = [target for target in targets if target is not terminal]
            for target in targets:
                target.send_key(key, character)

    def on_terminal_pasted(self, message: Terminal.Pasted) -> None:
        for target in self.terminals if self.broadcast else [message.terminal]:
            target.paste(message.text)

    def _command(self, key: str, character: str | None, terminal: Terminal) -> None:
        command = character if character and character.isprintable() else key
        index = terminal.number - 1
        if command in ("1", "2", "3", "4"):
            self._show(self.terminals[int(command) - 1])
        elif command in ("left", "right"):
            self._show(self.terminals[index ^ 1])
        elif command in ("up", "down"):
            self._show(self.terminals[index ^ 2])
        elif command in ("tab", "o", "\t"):
            self._show(self.terminals[(index + 1) % len(self.terminals)])
        elif command == "z":
            self.query_one(Grid).toggle_class("zoomed")
            self._show(terminal)
        elif command == "r":
            terminal.restart()
        elif command == "b":
            self.broadcast = not self.broadcast
        elif command == "pageup":
            terminal.scroll_pages(1)
        elif command == "pagedown":
            terminal.scroll_pages(-1)
        elif command == PREFIX:
            terminal.send_key(key, character)
        elif command == "?":
            self.push_screen(Help())
        elif command == "q":
            self.exit()
