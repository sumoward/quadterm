"""Terminal emulation: pyte plus what full screen programs need and pyte lacks.

pyte has no scrollback, alternate screen, scroll or repeat sequences, and misreads
sequences with private markers as ordinary ones, so escape sequences are tokenised
here first and only the ones pyte understands reach it.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict, deque
from collections.abc import Callable

import pyte
from pyte import modes
from pyte.screens import Margins, StaticDefaultDict
from wcwidth import wcwidth

SCROLLBACK = 2000

_ESCAPE = re.compile(
    r"\x1b(?:"
    r"\[(?P<private>[<=>?]?)(?P<params>[0-9;:]*)(?P<inter>[ -/]*)(?P<final>[@-~])"
    r"|\](?P<osc>[^\x07\x1b]*)(?:\x07|\x1b\\)"
    r"|[P_^X][^\x1b]*\x1b\\"
    r"|(?P<short>[()*+#%][ -~]|(?![\[\]P_^X])[0-~])"
    r")"
)
_INCOMPLETE = re.compile(
    r"\x1b(?:\[[<=>?0-9;: -/]*|\][^\x07\x1b]*\x1b?|[P_^X][^\x1b]*\x1b?|[()*+#%])?"
)
_PENDING_LIMIT = 100_000
_ALT_MODES = {47, 1047, 1049}
# pyte modes for DEC private modes are the number shifted by five bits.
APP_CURSOR = 1 << 5
MOUSE_CLICK = 1000 << 5
MOUSE_DRAG = 1002 << 5
MOUSE_MOTION = 1003 << 5
MOUSE_SGR = 1006 << 5
BRACKETED_PASTE = 2004 << 5


def _variation_selector(char: str) -> bool:
    return "\ufe00" <= char <= "\ufe0f" or "\U000e0100" <= char <= "\U000e01ef"


class Screen(pyte.Screen):
    def __init__(self, columns: int, rows: int, reply: Callable[[str], None]) -> None:
        self.history: deque = deque(maxlen=SCROLLBACK)
        self.scrolled = 0
        self.saved_primary = None
        self._reply = reply
        super().__init__(columns, rows)

    @property
    def alternate(self) -> bool:
        return self.saved_primary is not None

    def reset(self) -> None:
        self.saved_primary = None
        super().reset()

    def write_process_input(self, data: str) -> None:
        self._reply(data)

    def _blank_buffer(self):
        return defaultdict(lambda: StaticDefaultDict(self.default_char))

    def _keep(self, row: int) -> None:
        if not self.alternate:
            self.history.append(self.buffer[row])
            self.scrolled += 1

    def draw(self, data: str) -> None:
        """pyte stops drawing a run at a zero-width character it cannot combine."""
        if data.isascii():
            super().draw(data)
            return
        run = ""
        for char in data:
            if wcwidth(char) > 0 or unicodedata.combining(char):
                run += char
            elif unicodedata.category(char).startswith("M") and not _variation_selector(char):
                super().draw(run)
                run = ""
                self._attach(char)
        super().draw(run)

    def _attach(self, mark: str) -> None:
        x, y = self.cursor.x - 1, self.cursor.y
        if x < 0:
            x, y = self.columns - 1, y - 1
        if y < 0:
            return
        if not self.buffer[y][x].data and x:  # second cell of a wide character
            x -= 1
        cell = self.buffer[y][x]
        self.buffer[y][x] = cell._replace(data=cell.data + mark)
        self.dirty.add(y)

    def end_pending_wrap(self) -> None:
        """pyte parks the cursor one past the last column; moving must start from the last."""
        self.cursor.x = min(self.cursor.x, self.columns - 1)

    def linefeed(self) -> None:
        self.end_pending_wrap()
        super().linefeed()

    def backspace(self) -> None:
        self.end_pending_wrap()
        super().backspace()

    def index(self) -> None:
        top, bottom = self.margins or Margins(0, self.lines - 1)
        if top == 0 and self.cursor.y == bottom:
            self._keep(0)
        super().index()

    def erase_in_display(self, how: int = 0, *args, **kwargs) -> None:
        if how == 3:
            self.history.clear()
            return
        # pyte only repaints cells already written, losing the background colour elsewhere.
        if how == 0:
            rows = range(self.cursor.y + 1, self.lines)
        elif how == 1:
            rows = range(self.cursor.y)
        else:
            rows = range(self.lines)
        for y in rows:
            line = self.buffer[y]
            for x in range(self.columns):
                line[x] = self.cursor.attrs
        self.dirty.update(rows)
        if how in (0, 1):
            self.erase_in_line(how)

    def enter_alternate(self) -> None:
        if not self.alternate:
            self.saved_primary = (self.buffer, self.cursor.x, self.cursor.y, self.cursor.attrs)
            self.buffer = self._blank_buffer()
            self.margins = None

    def leave_alternate(self) -> None:
        if self.alternate:
            self.buffer, x, y, self.cursor.attrs = self.saved_primary
            self.saved_primary = None
            self.margins = None
            self.cursor.x = min(x, self.columns - 1)
            self.cursor.y = min(y, self.lines - 1)

    def scroll_region(self, count: int) -> None:
        """Scroll the scrolling region up (positive) or down (negative)."""
        top, bottom = self.margins or Margins(0, self.lines - 1)
        x, y = self.cursor.x, self.cursor.y
        for _ in range(min(abs(count), bottom - top + 1)):
            if count > 0:
                self.cursor.y = bottom
                self.index()
            else:
                self.cursor.y = top
                self.reverse_index()
        self.cursor.x, self.cursor.y = x, y

    def resize(self, lines: int | None = None, columns: int | None = None) -> None:
        lines = lines or self.lines
        columns = columns or self.columns
        if (lines, columns) == (self.lines, self.columns):
            return
        if lines != self.lines:
            self.buffer, self.cursor.y = self._resize_rows(
                self.buffer, self.cursor.y, lines, not self.alternate
            )
            if self.alternate:  # the screen waiting underneath has to fit too
                buffer, x, y, attrs = self.saved_primary
                buffer, y = self._resize_rows(buffer, y, lines, True)
                self.saved_primary = (buffer, x, y, attrs)
        if columns < self.columns:
            buffers = [self.buffer, self.saved_primary[0]] if self.alternate else [self.buffer]
            for buffer in buffers:
                for line in buffer.values():
                    for x in range(columns, self.columns):
                        line.pop(x, None)
        self.tabstops = {stop for stop in self.tabstops if stop < columns}
        self.tabstops.update(range(8, columns, 8))
        self.lines, self.columns = lines, columns
        self.margins = None
        self.cursor.x = min(self.cursor.x, columns - 1)
        self.dirty.update(range(lines))

    def _resize_rows(self, buffer, cursor_y: int, lines: int, primary: bool):
        """Keep the text around the cursor; the primary screen trades rows with the scrollback."""
        if lines < self.lines:
            shift = -max(0, cursor_y - lines + 1)
            if primary:
                for row in range(-shift):
                    self.history.append(buffer[row])
                    self.scrolled += 1
        elif cursor_y == self.lines - 1 and primary:
            shift = min(lines - self.lines, len(self.history))
        else:
            shift = 0
        resized = self._blank_buffer()
        for row, line in buffer.items():
            if 0 <= row + shift < lines:
                resized[row + shift] = line
        for row in range(shift - 1, -1, -1):
            resized[row] = self.history.pop()
        return resized, min(max(cursor_y + shift, 0), lines - 1)


class Emulator:
    def __init__(self, columns: int, rows: int, reply: Callable[[str], None]) -> None:
        self.screen = Screen(columns, rows, reply)
        self._stream = pyte.Stream(self.screen)
        self._reply = reply
        self._pending = ""
        self._last = ""

    def feed(self, data: str) -> None:
        data = self._pending + data
        self._pending = ""
        start = 0
        while (escape := data.find("\x1b", start)) >= 0:
            self._text(data[start:escape])
            match = _ESCAPE.match(data, escape)
            if match:
                self._sequence(match)
                start = match.end()
            elif len(data) - escape < _PENDING_LIMIT and _INCOMPLETE.fullmatch(data, escape):
                self._pending = data[escape:]
                return
            else:
                start = escape + 1
        self._text(data[start:])

    def _text(self, text: str) -> None:
        if text:
            self._stream.feed(text)
            self._last = next((char for char in reversed(text) if char.isprintable()), self._last)

    def _sequence(self, match: re.Match) -> None:
        screen = self.screen
        if match["final"]:
            self._csi(match["private"], match["params"], match["inter"], match["final"])
        elif match["osc"] is not None:
            # Programs ask for the colours to decide between light and dark themes.
            if match["osc"] == "10;?":
                self._reply("\x1b]10;rgb:f2f2/dfdf/cece\x1b\\")
            elif match["osc"] == "11;?":
                self._reply("\x1b]11;rgb:1a1a/1818/1717\x1b\\")
        elif match["short"] is not None:
            short = match["short"]
            if short == "M":
                screen.reverse_index()
            elif len(short) == 1 and short in "cDEH78":
                self._stream.feed("\x1b" + short)

    def _csi(self, private: str, params: str, inter: str, final: str) -> None:
        screen = self.screen
        if inter or private in ("<", "=", ">"):
            return
        if ":" in params:
            params = _flatten_subparameters(params)
            if params is None:
                return
        numbers = [int(part or 0) for part in params.split(";")]
        if final not in "bchlmns":
            screen.end_pending_wrap()
        if private == "?":
            if final not in "hl":
                return
            if _ALT_MODES.intersection(numbers):
                screen.enter_alternate() if final == "h" else screen.leave_alternate()
                if final == "h":
                    screen.erase_in_display(2)
                    screen.cursor_position()
                numbers = [n for n in numbers if n not in _ALT_MODES]
            if numbers:
                method = screen.set_mode if final == "h" else screen.reset_mode
                method(*numbers, private=True)
            if modes.DECTCEM in screen.mode:
                screen.cursor.hidden = False
        elif final in "ST":
            count = numbers[0] or 1
            screen.scroll_region(count if final == "S" else -count)
        elif final == "b":
            if self._last:
                self._stream.feed(self._last * min(numbers[0] or 1, screen.columns * screen.lines))
        elif final == "s":
            screen.save_cursor()
        elif final == "u":
            screen.restore_cursor()
        else:
            self._stream.feed(f"\x1b[{params}{final}")


def _flatten_subparameters(params: str) -> str | None:
    """Rewrite ``38:2::r:g:b`` style colours and drop styles such as ``4:3``."""
    parts = []
    for part in params.split(";"):
        if ":" not in part:
            parts.append(part)
            continue
        sub = part.split(":")
        if sub[0] in ("38", "48") and len(sub) >= 3:
            if sub[1] == "2":
                parts.extend([sub[0], "2", *sub[-3:]])
            else:
                parts.extend([sub[0], sub[1], sub[2]])
        elif sub[0] != "58":
            parts.append("24" if sub[:2] == ["4", "0"] else sub[0])
    return ";".join(parts) if parts else None
