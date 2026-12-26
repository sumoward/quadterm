"""The app driving real child processes: a PTY on POSIX, ConPTY on Windows."""

import asyncio
import os
import signal
import subprocess
import sys
import time
from unittest.mock import Mock

import pytest
from textual import events

from quadterm.app import QuadTerm
from quadterm.config import PaneSpec, default_panes
from quadterm.pty import PosixPty
from quadterm.terminal import Terminal


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group signals")
def test_posix_terminate_reaps_process_that_exits_before_sigkill(monkeypatch):
    pty = PosixPty.__new__(PosixPty)
    pty._process = Mock(pid=123)
    pty._process.poll.return_value = None
    pty._process.wait.side_effect = [subprocess.TimeoutExpired("pane", 0.5), 0]
    killpg = Mock(side_effect=[None, ProcessLookupError])
    monkeypatch.setattr(os, "killpg", killpg)

    pty._terminate()

    killpg.assert_called_with(123, signal.SIGKILL)
    pty._process.wait.assert_called_with()


# Prints its size, then echoes each line it is given; "quit" exits with status 3.
CHILD = """\
import shutil, sys
print("ready", flush=True)
for line in sys.stdin:
    line = line.strip()
    if line == "quit":
        sys.exit(3)
    if line == "size":
        size = shutil.get_terminal_size()
        print(f"size={size.columns}x{size.lines}", flush=True)
    else:
        print(f"got<{line}>", flush=True)
"""


@pytest.fixture
def app(tmp_path):
    script = tmp_path / "child.py"
    script.write_text(CHILD)
    command = f'"{sys.executable}" "{script}"'
    return QuadTerm([PaneSpec(f"pane {n}", command) for n in range(1, 5)])


def text(terminal: Terminal) -> str:
    return "\n".join(line.rstrip() for line in terminal.screen_model.display)


async def until(pilot, condition, timeout=20.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, [text(t) for t in pilot.app.query(Terminal)]
        await asyncio.sleep(0.05)
        await pilot.pause()


async def ready(pilot):
    await until(pilot, lambda: all("ready" in text(t) for t in pilot.app.query(Terminal)))
    return list(pilot.app.query(Terminal))


async def type_line(pilot, line):
    await pilot.press(*line, "enter")


async def test_four_live_panes_and_input_goes_to_the_focused_one(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        assert len(panes) == 4 and app.focused is panes[0]
        await type_line(pilot, "first")
        await until(pilot, lambda: "got<first>" in text(panes[0]))
        await pilot.press("ctrl+b", "4")
        await type_line(pilot, "last")
        await until(pilot, lambda: "got<last>" in text(panes[3]))
        assert not any("got<" in text(t) for t in panes[1:3])


async def test_moving_between_panes(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        for key, expected in [("right", 1), ("down", 3), ("left", 2), ("up", 0), ("o", 1)]:
            await pilot.press("ctrl+b", key)
            assert app.focused is panes[expected], key
        await pilot.click("#pane-3")
        assert app.focused is panes[2]


async def test_broadcast(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        await pilot.press("ctrl+b", "b")
        await type_line(pilot, "all")
        await until(pilot, lambda: all("got<all>" in text(t) for t in panes))


async def test_zoom_resizes_the_child(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        small = tuple(panes[0].content_size)
        await pilot.press("ctrl+b", "z")
        await until(pilot, lambda: panes[0].content_size.width > small[0])
        assert [t.display for t in panes] == [True, False, False, False]
        big = panes[0].content_size
        await type_line(pilot, "size")
        await until(pilot, lambda: f"size={big.width}x{big.height}" in text(panes[0]))
        await pilot.press("ctrl+b", "z")
        await until(pilot, lambda: tuple(panes[0].content_size) == small)
        assert all(t.display for t in panes)


async def test_exit_status_then_enter_restarts(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        await type_line(pilot, "quit")
        await until(pilot, lambda: panes[0].status is not None)
        assert panes[0].status == 3
        assert "exited 3" in str(panes[0].border_subtitle)
        await pilot.press("enter")
        await until(pilot, lambda: panes[0].status is None and "ready" in text(panes[0]))


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX PTY UTF-8 decoder")
@pytest.mark.parametrize(("output", "expected"), [("61c3a9", "aé"), ("61c3", "a\ufffd"), ("", "")])
async def test_posix_pty_decodes_final_output(output, expected):
    command = f""" "{sys.executable}" -c "import os; os.write(1, bytes.fromhex('{output}'))" """
    app = QuadTerm([PaneSpec("pane", command)] * 4)
    async with app.run_test(size=(120, 40)) as pilot:
        pane = app.query_one("#pane-1", Terminal)
        await until(pilot, lambda: pane.status is not None)
        assert pane.status == 0
        assert text(pane).strip() == expected


async def test_restart_replaces_the_process(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        old = panes[0].process
        await pilot.press("ctrl+b", "r")
        await until(pilot, lambda: panes[0].process is not old and "ready" in text(panes[0]))
        await until(pilot, lambda: old.finished or old.exit_status is not None)


async def test_terminal_shortcuts_do_not_quit_but_prefix_q_does(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        await pilot.press("ctrl+q", "ctrl+p")
        assert app.is_running and len(app.screen_stack) == 1
        processes = [t.process for t in panes]
        await pilot.press("ctrl+b", "q")
        await pilot.pause()
    await asyncio.sleep(0.5)
    assert all(p.exit_status is not None for p in processes)


async def test_help_opens_and_closes(app):
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(pilot)
        await pilot.press("ctrl+b", "question_mark")
        assert len(app.screen_stack) == 2
        await pilot.press("x")
        assert len(app.screen_stack) == 1


async def test_scrollback_view(tmp_path):
    script = tmp_path / "many.py"
    script.write_text("for n in range(200): print(f'row{n}')\ninput()\n")
    spec = PaneSpec("a", f'"{sys.executable}" "{script}"')
    app = QuadTerm([spec] * 4)
    async with app.run_test(size=(100, 30)) as pilot:
        pane = app.query_one("#pane-1", Terminal)
        await until(pilot, lambda: "row199" in text(pane))
        await pilot.press("ctrl+b", "pageup")
        assert pane.offset_lines > 0
        shown = pane.render_line(0).text.strip()
        assert shown.startswith("row") and shown != text(pane).splitlines()[0]
        await pilot.press("enter")
        assert pane.offset_lines == 0


async def test_missing_folder_is_reported_in_the_pane(tmp_path):
    spec = PaneSpec("a", None, str(tmp_path / "nope"))
    app = QuadTerm([spec] * 4)
    async with app.run_test(size=(100, 30)) as pilot:
        pane = app.query_one("#pane-1", Terminal)
        await until(pilot, lambda: pane.status == 127)
        assert "no such directory" in text(pane).replace("\n", "")


@pytest.mark.parametrize("name", ["[/]", "[ bold]x", "[$x]", "a\\[b", "[@click=quit]y"])
async def test_names_and_commands_are_not_read_as_markup(name):
    app = QuadTerm([PaneSpec(name, f'"{sys.executable}" -c "input()" "{name}"')] * 4)
    async with app.run_test(size=(120, 40)) as pilot:
        pane = app.query_one("#pane-1", Terminal)
        await until(pilot, lambda: pane.process is not None)
        # The public getter re-encodes as markup, lossily; this is what gets drawn.
        assert pane._border_title.plain == f"1 · {name}"


async def test_broadcast_carries_on_when_the_focused_pane_has_exited(app):
    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        await type_line(pilot, "quit")
        await until(pilot, lambda: panes[0].status is not None)
        await pilot.press("ctrl+b", "b", *"still", "enter")
        await until(pilot, lambda: all("got<still>" in text(t) for t in panes[1:]))
        await until(pilot, lambda: panes[0].status is None and "ready" in text(panes[0]))
        assert "got<" not in text(panes[0])


@pytest.mark.parametrize(
    "tracking, expected",
    [
        (1000, ["<0;1;1M", "<0;4;1m"]),
        (1002, ["<0;1;1M", "<32;3;1M", "<0;4;1m"]),
        (1003, ["<35;2;1M", "<0;1;1M", "<32;3;1M", "<0;4;1m"]),
    ],
)
async def test_mouse_movement_follows_the_tracking_mode(app, tracking, expected):
    async with app.run_test(size=(120, 40)) as pilot:
        pane = (await ready(pilot))[0]
        sent = []
        pane.process.write = sent.append
        pane.emulator.feed(f"\x1b[?{tracking}h\x1b[?1006h")

        def mouse(kind, x, button):
            at = (pane.content_region.x + x, pane.content_region.y)
            app.post_message(kind(None, *at, 0, 0, button, False, False, False, *at))

        mouse(events.MouseMove, 1, 0)
        mouse(events.MouseDown, 0, 1)
        mouse(events.MouseMove, 2, 1)
        mouse(events.MouseMove, 2, 1)
        mouse(events.MouseUp, 3, 1)
        await pilot.pause()
        assert sent == [f"\x1b[{report}" for report in expected]


async def test_drags_stay_with_the_pane_where_the_button_went_down(app):
    async with app.run_test(size=(120, 40)) as pilot:
        first, second = (await ready(pilot))[:2]
        sent = {first: [], second: []}
        for pane in sent:
            pane.process.write = sent[pane].append
            pane.emulator.feed("\x1b[?1003h\x1b[?1006h")

        async def mouse(kind, pane, x, button):
            at = (pane.content_region.x + x, pane.content_region.y)
            app.post_message(kind(None, *at, 0, 0, button, False, False, False, *at))
            await pilot.pause()

        await mouse(events.MouseDown, first, 0, 1)
        await mouse(events.MouseMove, second, 5, 1)
        await mouse(events.MouseUp, second, 5, 1)
        edge = first.content_size.width
        assert sent[first] == [f"\x1b[<{r}" for r in ("0;1;1M", f"32;{edge};1M", f"0;{edge};1m")]
        assert sent[second] == []

        sent[first].clear()
        await mouse(events.MouseMove, second, 2, 1)  # pressed outside both panes
        await mouse(events.MouseUp, second, 2, 1)
        assert sent[second] == []
        await mouse(events.MouseMove, second, 3, 0)
        assert sent[second] == ["\x1b[<35;4;1M"]


@pytest.mark.parametrize("bracketed", [False, True])
async def test_paste(app, bracketed):
    async with app.run_test(size=(120, 40)) as pilot:
        pane = (await ready(pilot))[0]
        sent = []
        pane.process.write = sent.append
        if bracketed:
            pane.emulator.feed("\x1b[?2004h")
        pane.post_message(events.Paste("one\r\ntwo\n\x1b[201~three"))
        await until(pilot, lambda: sent)
        if bracketed:
            assert sent == ["\x1b[200~one\rtwo\r[201~three\x1b[201~"]
        else:
            assert sent == ["one\rtwo\r\x1b[201~three"]


async def test_wheel_scrolls_history_unless_the_program_wants_it(app):
    async with app.run_test(size=(120, 40)) as pilot:
        pane = (await ready(pilot))[0]
        sent = []
        pane.process.write = sent.append
        pane.emulator.feed("line\r\n" * 100)

        async def wheel():
            at = (pane.content_region.x, pane.content_region.y)
            event = events.MouseScrollUp(None, *at, 0, 0, 0, False, False, False, *at)
            app.post_message(event)
            await pilot.pause()

        await wheel()
        assert pane.offset_lines == 3 and sent == []
        pane.emulator.feed("\x1b[?1049h")
        await wheel()
        assert sent == ["\x1b[A"] * 3
        sent.clear()
        pane.emulator.feed("\x1b[?1000h\x1b[?1006h")
        await wheel()
        assert sent == ["\x1b[<64;1;1M"]


async def test_default_panes_run_copilot_when_it_is_installed(tmp_path, monkeypatch):
    if sys.platform == "win32":
        (tmp_path / "copilot.cmd").write_text("@echo fake-copilot\n@pause >nul\n")
    else:
        script = tmp_path / "copilot"
        script.write_text("#!/bin/sh\necho fake-copilot\nread line\n")
        script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    app = QuadTerm(default_panes())
    async with app.run_test(size=(120, 40)) as pilot:
        panes = list(app.query(Terminal))
        await until(pilot, lambda: all("fake-copilot" in text(t) for t in panes))
        assert all(str(t.border_subtitle) == "copilot" for t in panes)


def track_mouse(*panes):
    sent = {pane: [] for pane in panes}
    for pane in panes:
        pane.process.write = sent[pane].append
        pane.emulator.feed("\x1b[?1002h\x1b[?1006h")
    return sent


def post_mouse(app, kind, pane, x, button):
    at = (pane.content_region.x + x, pane.content_region.y)
    app.post_message(kind(None, *at, 0, 0, button, False, False, False, *at))


async def test_release_arriving_with_the_press_does_not_leave_the_mouse_captured(app):
    async with app.run_test(size=(120, 40)) as pilot:
        first, second = (await ready(pilot))[:2]
        sent = track_mouse(first, second)
        post_mouse(app, events.MouseDown, first, 0, 1)
        post_mouse(app, events.MouseUp, second, 5, 1)
        await pilot.pause()
        assert len(sent[first]) == 2 and sent[first][1].endswith("m")
        assert app.mouse_captured is None
        post_mouse(app, events.MouseDown, second, 0, 1)
        post_mouse(app, events.MouseUp, second, 0, 1)
        await pilot.pause()
        assert sent[second] == ["\x1b[<0;1;1M", "\x1b[<0;1;1m"]


async def test_every_held_button_gets_its_release(app):
    async with app.run_test(size=(120, 40)) as pilot:
        pane = (await ready(pilot))[0]
        sent = track_mouse(pane)[pane]
        for kind, button in [
            (events.MouseDown, 1),
            (events.MouseDown, 3),
            (events.MouseUp, 1),
            (events.MouseUp, 3),
        ]:
            post_mouse(app, kind, pane, 0, button)
            await pilot.pause()
        assert sent == [f"\x1b[<{r}" for r in ("0;1;1M", "2;1;1M", "0;1;1m", "2;1;1m")]
        assert app.mouse_captured is None


async def test_a_release_that_never_arrived_is_made_up_on_the_next_move(app):
    async with app.run_test(size=(120, 40)) as pilot:
        pane = (await ready(pilot))[0]
        sent = track_mouse(pane)[pane]
        post_mouse(app, events.MouseDown, pane, 0, 1)
        await pilot.pause()
        post_mouse(app, events.MouseMove, pane, 2, 0)
        await pilot.pause()
        assert sent == ["\x1b[<0;1;1M", "\x1b[<0;3;1m"]
        assert app.mouse_captured is None


async def test_panes_start_in_their_folder(tmp_path, monkeypatch):
    home = tmp_path / "home"
    other = tmp_path / "other"
    home.mkdir()
    other.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    command = f'"{sys.executable}" -c "import os; print(os.path.basename(os.getcwd())); input()"'
    specs = [PaneSpec("a", command), PaneSpec("b", command, str(other))]
    specs += [PaneSpec("c", command), PaneSpec("d", command)]
    async with QuadTerm(specs).run_test(size=(120, 40)) as pilot:
        panes = list(pilot.app.query(Terminal))
        await until(pilot, lambda: "home" in text(panes[0]) and "other" in text(panes[1]))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows console records")
async def test_win32_modifier_null_does_not_break_prefix_or_leak_to_pane(app, monkeypatch):
    from threading import Event

    from textual.drivers import win32

    from quadterm.windows_driver import QuadTermWindowsDriver, _EventMonitor

    assert app.driver_class is QuadTermWindowsDriver
    modifiers = [(0x10, "\x00", 0x10), (0x11, "\x00", 0x08), (0x12, "\x00", 0x02)]

    async def press(*keys, down=True):
        exit_event = Event()
        received = []

        def read(_handle, records, _length, count):
            for i, (code, char, state) in enumerate(keys):
                record = records._obj[i]
                record.EventType = 1
                key = record.Event.KeyEvent
                key.bKeyDown = down
                key.wVirtualKeyCode = code
                key.uChar.UnicodeChar = char
                key.dwControlKeyState = state
            count._obj.value = len(keys)
            exit_event.set()

        def process(event):
            received.append(event.key)
            app._driver.process_message(event)

        with monkeypatch.context() as m:
            m.setattr(win32, "GetStdHandle", lambda _: 1)
            m.setattr(win32, "wait_for_handles", lambda handles, _: handles[0])
            m.setattr(win32.KERNEL32, "ReadConsoleInputW", read)
            _EventMonitor(asyncio.get_running_loop(), app, exit_event, process).run()
        await pilot.pause()
        return received

    async with app.run_test(size=(120, 40)) as pilot:
        panes = await ready(pilot)
        sent = []
        for pane in panes:
            pane.process.write = lambda data, pane=pane: sent.append((pane.number, data))

        assert await press(*modifiers) == []
        assert sent == []
        await pilot.press("ctrl+b")
        assert await press(*modifiers) == []
        assert app.prefix
        await pilot.press("question_mark")
        assert len(app.screen_stack) == 2
        assert await press(*modifiers) == []
        assert len(app.screen_stack) == 2
        await pilot.press("escape")
        assert len(app.screen_stack) == 1

        await pilot.press("ctrl+b")
        assert await press(*modifiers) == []
        await pilot.press("ctrl+b")
        assert sent == [(1, "\x02")]
        await pilot.press("ctrl+b", "2")
        ctrl_space = (0x20, "\x00", 0x08)
        ctrl_at = (0x32, "\x00", 0x18)
        assert await press(ctrl_space, down=False) == []
        assert await press((0x20, "\x00", 0), (0, "\x00", 0x08)) == []
        assert await press(*modifiers, ctrl_space, ctrl_at, (0, "\x00", 0)) == ["ctrl+@"] * 3
        assert await press((0x20, " ", 0)) == ["space"]
        assert sent == [(1, "\x02"), (2, "\x00"), (2, "\x00"), (2, "\x00"), (2, " ")]

        sent.clear()
        assert await press((0xC0, "\x00", 0x08), (0x30, "\x00", 0x04)) == ["ctrl+@"] * 2
        assert await press((0xC0, "\x00", 0), (0x30, "\x00", 0)) == []
        assert await press((0x25, "\x00", 0x08), (0x70, "\x00", 0x08)) == []
        assert await press((0x31, "\x00", 0x0A), (0x32, "\x00", 0x09)) == []
        assert sent == [(2, "\x00"), (2, "\x00")]


def test_windows_pty_resize_ignores_closed_handle():
    import threading

    from quadterm.pty import WindowsPty

    pty = object.__new__(WindowsPty)
    pty.exit_status = None
    pty._closed = threading.Event()

    class ClosedPty:
        def set_size(self, columns, rows):
            raise RuntimeError("The handle is invalid.")

    pty._pty = ClosedPty()
    pty.resize(40, 12)
