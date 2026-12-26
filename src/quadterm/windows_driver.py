"""Keep Windows console key metadata until modifier-only records are filtered."""

from __future__ import annotations

import asyncio
from ctypes import byref
from ctypes.wintypes import DWORD

from textual import constants
from textual._xterm_parser import XTermParser
from textual.drivers import win32
from textual.drivers._writer_thread import WriterThread
from textual.drivers.windows_driver import WindowsDriver

KEY_EVENT = 0x0001
WINDOW_BUFFER_SIZE_EVENT = 0x0004
CTRL_PRESSED = 0x000C  # LEFT_CTRL_PRESSED | RIGHT_CTRL_PRESSED
ALT_PRESSED = 0x0003  # LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED
VK_SPACE = 0x20
VK_0 = 0x30
VK_2 = 0x32
VK_OEM_3 = 0xC0
NUL_CTRL_KEYS = (VK_SPACE, VK_2, VK_0, VK_OEM_3)


def _key_character(record: win32.KEY_EVENT_RECORD) -> str:
    if not record.bKeyDown:
        return ""
    code = record.wVirtualKeyCode
    state = record.dwControlKeyState
    if code == 0 and state:
        return ""
    character = record.uChar.UnicodeChar
    # Conhost can report Ctrl+Space using digit or OEM keys, depending on the layout.
    if character == "\x00" and code:
        if not (state & CTRL_PRESSED and not (state & ALT_PRESSED) and code in NUL_CTRL_KEYS):
            return ""
    return character


class _EventMonitor(win32.EventMonitor):
    def run(self) -> None:
        parser = XTermParser(debug=constants.DEBUG)
        try:
            handle = win32.GetStdHandle(win32.STD_INPUT_HANDLE)
            records = (win32.INPUT_RECORD * 1024)()
            count = DWORD()
            read = win32.KERNEL32.ReadConsoleInputW
            while not self.exit_event.is_set():
                for event in parser.tick():
                    self.process_event(event)
                if win32.wait_for_handles([handle], 100) is None:
                    continue
                read(handle, byref(records), len(records), byref(count))
                keys: list[str] = []
                new_size = None
                for record in records[: count.value]:
                    if record.EventType == KEY_EVENT:
                        keys.append(_key_character(record.Event.KeyEvent))
                    elif record.EventType == WINDOW_BUFFER_SIZE_EVENT:
                        size = record.Event.WindowBufferSizeEvent.dwSize
                        new_size = (size.X, size.Y)

                # ReadConsoleInputW can return UTF-16 surrogate pairs as separate records.
                text = "".join(keys)
                if text:
                    decoded = text.encode("utf-16", "surrogatepass").decode("utf-16")
                    for event in parser.feed(decoded):
                        self.process_event(event)
                if new_size is not None:
                    self.on_size_change(*new_size)
        except Exception as error:
            self.app.log.error("EVENT MONITOR ERROR", error)


class QuadTermWindowsDriver(WindowsDriver):
    def start_application_mode(self) -> None:
        # Textual 8 constructs its monitor directly; keep its startup with our monitor.
        loop = asyncio.get_running_loop()
        self._restore_console = win32.enable_application_mode()
        self._writer_thread = WriterThread(self._file)
        self._writer_thread.start()

        self.write("\x1b[?1049h")
        self._enable_mouse_support()
        self.write("\x1b[?25l")
        self.write("\x1b[?1004h")
        self.write("\x1b[>1u")
        self.flush()
        self._enable_bracketed_paste()

        self._event_thread = _EventMonitor(loop, self._app, self.exit_event, self.process_message)
        self._event_thread.start()
