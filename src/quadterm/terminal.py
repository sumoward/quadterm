"""The widget for one pane: a child process, its emulated screen and its input."""

from __future__ import annotations

import sys
from functools import lru_cache

from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.content import Content
from textual.geometry import Offset
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget

from quadterm import emulator, pty
from quadterm.config import PaneSpec, resolve
from quadterm.keys import encode_key

INK = "#1a1817"
PAPER = "#f2dfce"
READ_LIMIT = 16 * 1024
WHEEL_LINES = 3

PALETTE = {
    "black": "#33302e",
    "red": "#e0607e",
    "green": "#96bf6d",
    "brown": "#e8b467",
    "blue": "#6fa8dc",
    "magenta": "#c08ac0",
    "cyan": "#5fbfc4",
    "white": "#e6d9ce",
    "brightblack": "#807973",
    "brightred": "#ff7a94",
    "brightgreen": "#b5dd8b",
    "brightbrown": "#ffd08a",
    "brightblue": "#94c4f5",
    "brightmagenta": "#dca8dc",
    "bfightmagenta": "#dca8dc",  # pyte's own spelling
    "brightcyan": "#86dde2",
    "brightwhite": "#fff1e5",
}


def _colour(value: str, fallback: str) -> str:
    if value == "default":
        return fallback
    return PALETTE.get(value) or f"#{value}"


@lru_cache(maxsize=4096)
def _style(fg, bg, bold, italics, underscore, strikethrough, reverse, blink) -> Style:
    return Style(
        color=_colour(fg, PAPER),
        bgcolor=_colour(bg, INK),
        bold=bold,
        italic=italics,
        underline=underscore,
        strike=strikethrough,
        reverse=reverse,
        blink=blink,
    )


class Terminal(Widget, can_focus=True):
    ALLOW_SELECT = False

    class Exited(Message):
        def __init__(self, terminal: Terminal) -> None:
            super().__init__()
            self.terminal = terminal

    class Typed(Message):
        """The user typed or pasted into this pane."""

        def __init__(self, terminal: Terminal, key: str, character: str | None) -> None:
            super().__init__()
            self.terminal = terminal
            self.key = key
            self.character = character

    class Pasted(Message):
        def __init__(self, terminal: Terminal, text: str) -> None:
            super().__init__()
            self.terminal = terminal
            self.text = text

    def __init__(self, number: int, spec: PaneSpec) -> None:
        super().__init__(id=f"pane-{number}")
        self.number = number
        self.spec = spec
        self.process: pty.BasePty | None = None
        self.emulator = emulator.Emulator(80, 24, self._reply)
        self.status: int | None = None
        self.offset_lines = 0
        self._mouse_cell = None
        self._held: set[int] = set()  # pressed here and reported to the program
        self.border_title = Content(f"{number} · {spec.name}")

    @property
    def screen_model(self) -> emulator.Screen:
        return self.emulator.screen

    @property
    def alive(self) -> bool:
        return self.process is not None and self.status is None

    def start(self) -> None:
        columns, rows = max(self.content_size.width, 2), max(self.content_size.height, 2)
        self.emulator = emulator.Emulator(columns, rows, self._reply)
        self.status = None
        self.offset_lines = 0
        launch = resolve(self.spec)
        label = f"{launch.label} ({launch.note})" if launch.note else launch.label
        self.border_subtitle = Content(label)
        try:
            self.process = pty.spawn(launch.argv, self.spec.cwd, columns, rows)
        except Exception as error:  # OSError on POSIX, WinptyError on Windows
            self.process = None
            self.status = 127
            self.emulator.feed(f"quadterm could not start {launch.label}:\r\n{error}\r\n")
            self._show_exit()
        self.refresh()

    def stop(self) -> None:
        if self.process is not None:
            self.process.close()

    def restart(self) -> None:
        self.stop()
        self.start()

    def on_unmount(self) -> None:
        self.stop()

    def poll(self) -> None:
        """Move pending output onto the screen; called on the app's frame timer."""
        if not self.alive:
            return
        data = self.process.take(READ_LIMIT)
        if data:
            screen = self.screen_model
            screen.scrolled = 0
            try:
                self.emulator.feed(data)
            except Exception as error:  # a sequence pyte chokes on must not end the app
                self.log.warning(f"pane {self.number}: {error!r}")
            if self.offset_lines:  # hold the view still while reading the scrollback
                self.offset_lines = min(self.offset_lines + screen.scrolled, len(screen.history))
            self.refresh()
        if self.process.finished:
            self.status = self.process.exit_status
            self._show_exit()
            self.post_message(self.Exited(self))

    def _show_exit(self) -> None:
        self.border_subtitle = f"exited {self.status} · Enter restarts"
        self.refresh()

    def _reply(self, data: str) -> None:
        if self.process is not None:
            self.process.write(data)

    def on_resize(self, event: events.Resize) -> None:
        columns, rows = self.content_size
        if columns < 2 or rows < 2:
            return
        if self.process is None and self.status is None:
            self.start()
            return
        self.screen_model.resize(rows, columns)
        self.offset_lines = 0
        if self.alive:
            self.process.resize(columns, rows)
        self.refresh()

    # Input

    def send_key(self, key: str, character: str | None) -> None:
        if not self.alive:
            return
        data = encode_key(key, character, emulator.APP_CURSOR in self.screen_model.mode)
        if data:
            self._scroll_to(0)
            self.process.write(data)

    def paste(self, text: str) -> None:
        if not self.alive:
            return
        text = text.replace("\r\n", "\r").replace("\n", "\r")
        if emulator.BRACKETED_PASTE in self.screen_model.mode:
            # An end marker inside the clipboard would let the rest run as typed input.
            text = f"\x1b[200~{text.replace(chr(27), '')}\x1b[201~"
        self._scroll_to(0)
        self.process.write(text)

    def on_paste(self, event: events.Paste) -> None:
        event.stop()
        self.post_message(self.Pasted(self, event.text))

    def scroll_pages(self, pages: int) -> None:
        self._scroll_to(self.offset_lines + pages * max(self.screen_model.lines - 1, 1))

    def _scroll_to(self, offset: int) -> None:
        limit = 0 if self.screen_model.alternate else len(self.screen_model.history)
        offset = max(0, min(offset, limit))
        if offset != self.offset_lines:
            self.offset_lines = offset
            self.refresh()

    # Mouse: forwarded to programs that ask for it, otherwise the wheel scrolls.

    def _tracking_mouse(self) -> bool:
        tracking = (emulator.MOUSE_CLICK, emulator.MOUSE_DRAG, emulator.MOUSE_MOTION)
        return self.alive and any(mode in self.screen_model.mode for mode in tracking)

    def _mouse_report(self, event: events.MouseEvent, button: int, released: bool = False) -> bool:
        mode = self.screen_model.mode
        position = self._mouse_position(event)
        if position is None or not self._tracking_mouse():
            return False
        x, y = position.x + 1, position.y + 1
        if emulator.MOUSE_SGR in mode:
            self.process.write(f"\x1b[<{button};{x};{y}{'m' if released else 'M'}")
        elif x < 224 and y < 224:
            code = 3 if released else button
            self.process.write(f"\x1b[M{chr(32 + code)}{chr(32 + x)}{chr(32 + y)}")
        return True

    def _mouse_position(self, event: events.MouseEvent) -> Offset | None:
        if not self._held:
            return event.get_content_offset(self)
        # A drag that started here stays with this pane, pinned to its edges.
        x, y = event.get_content_offset_capture(self)
        width, height = self.content_size
        return Offset(min(max(x, 0), width - 1), min(max(y, 0), height - 1))

    def post_message(self, message: Message) -> bool:
        # Capture as the press is routed, not when it is handled: a release arriving in the
        # same read would otherwise go elsewhere and leave the mouse captured.
        if isinstance(message, events.MouseDown) and 1 <= message.button <= 3:
            if self._tracking_mouse():
                self.capture_mouse()
        return super().post_message(message)

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self.focus()
        self._mouse_cell = event.get_content_offset(self)
        if 1 <= event.button <= 3 and self._mouse_report(event, event.button - 1):
            self._held.add(event.button)
        elif not self._held:
            self.release_mouse()

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if event.button in self._held:
            self._release(event, event.button)
        if not self._held:
            self.release_mouse()

    def _release(self, event: events.MouseEvent, button: int) -> None:
        self._mouse_report(event, button - 1, released=True)
        self._held.discard(button)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if event.button and event.button not in self._held:
            return  # pressed somewhere else, so this program never saw the press
        if not event.button and self._held:  # the release got lost, e.g. outside the window
            for button in sorted(self._held):
                self._release(event, button)
            self.release_mouse()
        mode = self.screen_model.mode
        button = event.button - 1 if event.button else 3  # 3: none held
        if emulator.MOUSE_MOTION not in mode and (emulator.MOUSE_DRAG not in mode or button == 3):
            return
        cell = self._mouse_position(event)
        if cell != self._mouse_cell:
            self._mouse_cell = cell
            self._mouse_report(event, 32 + button)

    def _wheel(self, event: events.MouseEvent, button: int, direction: int) -> None:
        event.stop()
        if self._mouse_report(event, button):
            return
        if self.screen_model.alternate:
            for _ in range(WHEEL_LINES):
                self.send_key("up" if direction > 0 else "down", None)
        else:
            self._scroll_to(self.offset_lines + direction * WHEEL_LINES)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._wheel(event, 64, 1)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._wheel(event, 65, -1)

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        # Textual's Windows driver turns bare modifier presses (Shift, Ctrl, Alt) into ctrl+@ / NUL.
        if sys.platform == "win32" and event.key == "ctrl+@":
            return
        self.post_message(self.Typed(self, event.key, event.character))

    # Drawing

    def on_focus(self) -> None:
        self.refresh()

    def on_blur(self) -> None:
        self.refresh()

    def render_line(self, y: int) -> Strip:
        screen = self.screen_model
        width = self.content_size.width
        blank = _style("default", "default", False, False, False, False, False, False)
        offset = self.offset_lines
        if y < offset:
            line = screen.history[len(screen.history) - offset + y]
            row = None
        elif y - offset < screen.lines:
            row = y - offset
            line = screen.buffer.get(row, {})
        else:
            return Strip([Segment(" " * width, blank)], width)

        cursor = None
        if self.has_focus and self.alive and not screen.cursor.hidden and row == screen.cursor.y:
            cursor = min(screen.cursor.x, screen.columns - 1)

        segments: list[Segment] = []
        text, style = "", blank
        for x in range(min(width, screen.columns)):
            char = line.get(x, screen.default_char)
            if not char.data:  # second cell of a wide character
                continue
            char_style = _style(*char[1:])
            if x == cursor:
                char_style = char_style + Style(reverse=not char.reverse)
            if char_style != style:
                if text:
                    segments.append(Segment(text, style))
                text, style = "", char_style
            text += char.data
        if text:
            segments.append(Segment(text, style))
        strip = Strip(segments)
        return strip.adjust_cell_length(width, blank)
