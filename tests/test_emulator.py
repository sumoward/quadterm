import pytest

from quadterm import emulator
from quadterm.keys import encode_key
from quadterm.pty import split_program


def make(columns=10, rows=4):
    replies = []
    return emulator.Emulator(columns, rows, replies.append), replies


def lines(term):
    return [line.rstrip() for line in term.screen.display]


def test_private_marker_sequences_do_not_leak_or_restyle():
    term, _ = make()
    term.feed("\x1b[>4;2m\x1b[>1u\x1b[<u\x1b[?u\x1b[2 q\x1b[?2026$p\x1bP+q544e\x1b\\ok")
    assert lines(term)[0] == "ok"
    assert not term.screen.cursor.attrs.underscore


@pytest.mark.parametrize("size", [1, 3, 7])
def test_sequences_split_across_reads(size):
    data = "\x1b]0;title\x07\x1b[31mred\x1b[0m\x1b[>q \x1b(Bend"
    term, _ = make()
    for start in range(0, len(data), size):
        term.feed(data[start : start + size])
    assert lines(term)[0] == "red end"
    assert term.screen.buffer[0][0].fg == "red"


def test_colon_colours():
    term, _ = make()
    term.feed("\x1b[38:2::1:2:3;4:3ma\x1b[4:0mb")
    first, second = term.screen.buffer[0][0], term.screen.buffer[0][1]
    assert (first.fg, first.underscore, second.underscore) == ("010203", True, False)


def test_scrollback_and_clear():
    term, _ = make()
    term.feed("".join(f"{n}\r\n" for n in range(8)))
    assert lines(term) == ["5", "6", "7", ""]
    assert len(term.screen.history) == 5
    term.feed("\x1b[3J")
    assert not term.screen.history and lines(term)[0] == "5"


def test_alternate_screen_restores_the_primary():
    term, _ = make()
    term.feed("shell$ \x1b[?1049h\x1b[Hfull screen\r\n\r\n\r\n\r\n\r\n")
    assert term.screen.alternate and not term.screen.history
    term.feed("\x1b[?1049l")
    assert lines(term)[0] == "shell$" and term.screen.cursor.x == 7


def test_scroll_and_repeat_sequences():
    term, _ = make()
    term.feed("a\r\nb\r\nc\r\nd\x1b[2S")
    assert lines(term) == ["c", "d", "", ""]
    term.feed("\x1b[1T")
    assert lines(term) == ["", "c", "d", ""]
    term.feed("\x1b[H-\x1b[4b")
    assert lines(term)[0] == "-----"


@pytest.mark.parametrize("chunks", [("AB\r\n\x1b[2b",), ("AB", "\r", "\n\x1b[2b")])
def test_repeat_keeps_the_last_printable_character_across_chunks(chunks):
    term, _ = make()
    for chunk in chunks:
        term.feed(chunk)
    assert lines(term) == ["AB", "BB", "", ""]


@pytest.mark.parametrize("space", ["\u00a0", "\u2002"])
def test_repeat_repeats_unicode_space_cells(space):
    term, _ = make()
    term.feed(f"a{space}\x1b[2b")
    assert term.screen.display[0][:4] == f"a{space * 3}"


def test_moving_off_the_last_column_clears_the_pending_wrap():
    # What Copilot CLI does to draw a border up to the edge and then move up.
    term, _ = make()
    term.feed("\r\n\r\n123456789\x1b[?7l0\x1b[?7h\x1b[2A|")
    assert lines(term) == ["         |", "", "1234567890", ""]


def test_queries_are_answered():
    term, replies = make()
    term.feed("ab\x1b[6n\x1b[c\x1b]11;?\x07")
    assert replies == ["\x1b[1;3R", "\x1b[?6c", "\x1b]11;rgb:1a1a/1818/1717\x1b\\"]


def test_erase_paints_the_whole_background():
    term, _ = make()
    term.feed("\x1b[44m\x1b[2J")
    assert term.screen.buffer[3][9].bg == "blue"


def test_resize_keeps_the_cursor_line_and_brings_it_back():
    term, _ = make(10, 6)
    term.feed("1\r\n2\r\n3\r\n4\r\n5\r\n6")
    term.screen.resize(3, 10)
    assert lines(term) == ["4", "5", "6"]
    term.screen.resize(6, 10)
    assert lines(term) == ["1", "2", "3", "4", "5", "6"]
    assert term.screen.cursor.y == 5


def test_shrinking_a_mostly_empty_screen_keeps_the_top():
    term, _ = make(10, 10)
    term.feed("$ ")
    term.screen.resize(4, 8)
    assert lines(term)[0] == "$"


@pytest.mark.parametrize(
    "key, character, expected",
    [
        ("a", "a", "a"),
        ("A", "A", "A"),
        ("question_mark", "?", "?"),
        ("enter", "\r", "\r"),
        ("shift+enter", None, "\x1b\r"),
        ("backspace", "\x7f", "\x7f"),
        ("ctrl+c", "\x03", "\x03"),
        ("ctrl+q", None, "\x11"),
        ("ctrl+@", "\x00", "\x00"),
        ("ctrl+underscore", "\x1f", "\x1f"),
        ("alt+d", "d", "\x1bd"),
        ("alt+shift+a", None, "\x1bA"),
        ("alt+a", None, "\x1ba"),
        ("alt+full_stop", None, "\x1b."),
        ("alt+comma", None, "\x1b,"),
        ("alt+slash", None, "\x1b/"),
        ("alt+minus", None, "\x1b-"),
        ("alt+underscore", None, "\x1b_"),
        ("alt+backslash", None, "\x1b\\"),
        ("alt+at", None, "\x1b@"),
        ("alt+plus", None, "\x1b+"),
        ("alt+less_than_sign", None, "\x1b<"),
        ("shift+tab", None, "\x1b[Z"),
        ("up", None, "\x1b[A"),
        ("ctrl+left", None, "\x1b[1;5D"),
        ("delete", None, "\x1b[3~"),
        ("f1", None, "\x1bOP"),
        ("f12", None, "\x1b[24~"),
        ("ctrl+f13", None, ""),
    ],
)
def test_keys(key, character, expected):
    assert encode_key(key, character) == expected


def test_application_cursor_keys():
    assert encode_key("up", None, app_cursor=True) == "\x1bOA"


def test_split_program():
    assert split_program(r'"C:\a b\cmd.exe" /d /c "x"') == (r"C:\a b\cmd.exe", ' /d /c "x"')
    assert split_program(r'"C:\pwsh.exe"') == (r"C:\pwsh.exe", None)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("\u26a0\ufe0f warning", "\u26a0 warning"),
        ("a\u200db\u200bc", "abc"),
        ("\u0915\u0941 ok", "\u0915\u0941 ok"),
        ("e\u0301 ok", "\u00e9 ok"),
    ],
)
def test_zero_width_characters_do_not_cut_the_text_short(text, expected):
    term, _ = make()
    term.feed(text)
    assert lines(term)[0] == expected


@pytest.mark.parametrize("rows", [3, 9])
def test_resizing_in_the_alternate_screen_also_resizes_the_shell_screen(rows):
    term, _ = make(10, 6)
    term.feed("1\r\n2\r\n3\r\n4\r\n5\r\n$ 789012\x1b[?1049h")
    term.screen.resize(rows, 5)
    term.feed("\x1b[?1049l")
    screen = term.screen
    assert lines(term)[screen.cursor.y] == "$ 789"
    everything = ["".join(row[x].data for x in range(5)).rstrip() for row in screen.history]
    assert [line for line in everything + lines(term) if line] == ["1", "2", "3", "4", "5", "$ 789"]


def test_shrinking_drops_tab_stops_beyond_the_edge():
    term, _ = make(40, 4)
    term.screen.resize(4, 6)
    term.feed("\tx")
    assert lines(term)[0] == "     x"


def test_underline_colour_subparameter_does_not_reset_sgr():
    term, _ = make(40, 4)
    term.feed("\x1b[1;31mA\x1b[58:5:4mB")
    cell_a = term.screen.buffer[0][0]
    cell_b = term.screen.buffer[0][1]
    assert cell_a.fg == "red" and cell_a.bold is True
    assert cell_b.fg == "red" and cell_b.bold is True


@pytest.mark.parametrize("params", ["58:5:4;", ";58:5:4"])
def test_underline_colour_subparameter_keeps_empty_sgr_reset(params):
    term, _ = make(40, 4)
    term.feed(f"\x1b[1;31mA\x1b[{params}mB")
    cell = term.screen.buffer[0][1]
    assert cell.fg == "default" and not cell.bold
