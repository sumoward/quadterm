import sys
from pathlib import Path

import pytest

from quadterm import cli, config
from quadterm.config import COPILOT, ConfigError, PaneSpec


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    user = tmp_path / "user" / "quadterm.toml"
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(config, "user_config_path", lambda: user)
    return work, user


def panes_for(*argv):
    return cli.build_panes(cli.parser().parse_args(argv))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_no_arguments_gives_four_copilot_panes():
    panes, path = panes_for()
    assert path is None
    assert [p.command for p in panes] == [COPILOT] * 4


def test_folder_config_wins_over_user_config(isolated):
    work, user = isolated
    write(user, '[[pane]]\nname = "from user"\n')
    assert panes_for()[0][0].name == "from user"
    write(work / "quadterm.toml", '[[pane]]\nname = "from folder"\ncommand = "top"\n')
    panes, path = panes_for()
    assert path == work / "quadterm.toml"
    assert (panes[0].name, panes[0].command) == ("from folder", "top")
    assert [(p.name, p.command) for p in panes[1:]] == [
        ("pane 2", COPILOT),
        ("pane 3", COPILOT),
        ("pane 4", COPILOT),
    ]


def test_cwd_is_relative_to_the_config_file(isolated, tmp_path):
    path = write(tmp_path / "elsewhere" / "q.toml", '[[pane]]\ncwd = "sub"\n')
    panes, used = panes_for("--config", str(path))
    assert used == path
    assert panes[0].cwd == str(path.parent / "sub")
    assert panes[1].cwd == str(Path.home())


@pytest.mark.parametrize(
    "text, message",
    [
        ("[[pane]]\n" * 5, "at most 4"),
        ('[[pane]]\ncomand = "x"\n', "unknown key 'comand'"),
        ("[[pane]]\ncommand = 3\n", "must be a string"),
        ('[[panes]]\nname = "x"\n', "unknown setting"),
        ('[pane]\nname = "x"\n', "[[pane]] tables"),
        ("[[pane]\n", "quadterm.toml"),
    ],
)
def test_bad_config_is_explained(isolated, capsys, text, message):
    write(isolated[0] / "quadterm.toml", text)
    with pytest.raises(ConfigError, match=message.replace("[", r"\[").replace("]", r"\]")):
        panes_for()
    assert cli.main([]) == 2
    assert "quadterm:" in capsys.readouterr().err


def test_command_line_overrides(isolated):
    write(isolated[0] / "quadterm.toml", '[[pane]]\ncommand = "top"\n')
    assert [p.command for p in panes_for("--shell")[0]] == [None] * 4
    assert [p.command for p in panes_for("--copilot")[0]] == [COPILOT] * 4
    assert [p.command for p in panes_for("--command", "vim")[0]] == ["vim"] * 4
    panes = panes_for("--shell", "--pane", "2=git log", "--pane", "4=a=b")[0]
    assert [p.command for p in panes] == [None, "git log", None, "a=b"]
    for bad in ("5=x", "1", "x=y", "1= "):
        with pytest.raises(ConfigError):
            panes_for("--pane", bad)


def test_refuses_to_run_without_a_terminal(capsys):
    assert cli.main([]) == 2
    assert "interactive terminal" in capsys.readouterr().err


def test_copilot_falls_back_to_the_shell(monkeypatch):
    monkeypatch.setattr(config, "user_shell", lambda: "/bin/zsh")
    monkeypatch.setattr(config.shutil, "which", lambda name: None)
    monkeypatch.setattr(sys, "platform", "linux")
    launch = config.resolve(PaneSpec("a"))
    assert (launch.argv, launch.label, launch.note) == (
        ["/bin/zsh"],
        "zsh",
        "copilot not installed",
    )


def test_installed_copilot_is_used(monkeypatch):
    monkeypatch.setattr(config.shutil, "which", lambda name: "/usr/bin/copilot")
    monkeypatch.setattr(sys, "platform", "linux")
    assert config.resolve(PaneSpec("a")).argv == ["/bin/sh", "-c", "copilot"]


def test_windows_command_lines(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("COMSPEC", r"C:\Windows\cmd.exe")
    monkeypatch.setattr(config.shutil, "which", lambda name: None)
    launch = config.resolve(PaneSpec("a", command='echo "a b"'))
    assert launch.argv == r'"C:\Windows\cmd.exe" /d /s /c "echo "a b""'
    assert config.resolve(PaneSpec("a")).argv == r'"C:\Windows\cmd.exe"'


def test_windows_prefers_powershell(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    found = {"powershell": r"C:\ps\powershell.exe"}
    monkeypatch.setattr(config.shutil, "which", found.get)
    assert config.user_shell() == r"C:\ps\powershell.exe"
    found["pwsh"] = r"C:\ps7\pwsh.exe"
    assert config.user_shell() == r"C:\ps7\pwsh.exe"


def test_example_config_parses():
    example = Path(__file__).parent.parent / "quadterm.example.toml"
    assert [p.name for p in config.load_config(example)] == ["copilot", "python", "git", "notes"]


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.setenv("USERPROFILE", str(path))
    return path


def test_panes_open_in_the_home_folder_by_default(isolated, home):
    assert [p.cwd for p in panes_for()[0]] == [str(home)] * 4
    write(isolated[0] / "quadterm.toml", '[[pane]]\nname = "x"\ncwd = ""\n')
    assert [p.cwd for p in panes_for()[0]] == [str(home)] * 4


def test_top_level_cwd_applies_to_panes_without_their_own(isolated, home, monkeypatch):
    work = isolated[0]
    monkeypatch.setenv("QT_SUB", "deep")
    write(work / "quadterm.toml", 'cwd = "~/code"\n[[pane]]\n[[pane]]\ncwd = "$QT_SUB"\n')
    cwds = [Path(p.cwd) for p in panes_for()[0]]
    assert cwds == [home / "code", work / "deep", home / "code", home / "code"]


def test_cwd_flag_overrides_the_config(isolated, home):
    work = isolated[0]
    write(work / "quadterm.toml", 'cwd = "a"\n[[pane]]\ncwd = "b"\n')
    assert [Path(p.cwd) for p in panes_for("--cwd", "sub")[0]] == [work / "sub"] * 4
    assert [Path(p.cwd) for p in panes_for("--cwd", "~")[0]] == [home] * 4


def test_top_level_cwd_must_be_a_string(isolated):
    write(isolated[0] / "quadterm.toml", "cwd = 1\n")
    with pytest.raises(ConfigError, match="cwd must be a string"):
        panes_for()


def test_init_config_writes_once_and_prints_the_path(isolated, capsys):
    user = isolated[1]
    assert cli.main(["--init-config"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Created: ") and str(user.resolve()) in out and "Note" not in out
    assert config.load_config(user) == config.default_panes()

    user.write_text('cwd = "mine"\n', encoding="utf-8")
    write(isolated[0] / "quadterm.toml", "")
    assert cli.main(["--init-config"]) == 0
    out = capsys.readouterr().out
    assert "left unchanged" in out and "Note:" in out
    assert user.read_text(encoding="utf-8") == 'cwd = "mine"\n'


def test_starter_config_is_valid_with_every_setting_switched_on(tmp_path):
    lines = config.STARTER_CONFIG.splitlines()
    enabled = [ln[2:] if ln.startswith(("# cwd", "# command")) else ln for ln in lines]
    panes = config.load_config(write(tmp_path / "q.toml", "\n".join(enabled)))
    assert [p.cwd for p in panes] == [config.folder("~/projects", tmp_path)] * 4


def test_init_config_reports_a_folder_it_cannot_create(isolated, capsys):
    isolated[1].parent.write_text("a file where the folder should be", encoding="utf-8")
    assert cli.main(["--init-config"]) == 2
    assert "quadterm:" in capsys.readouterr().err


def test_starts_without_a_home_folder(isolated, monkeypatch):
    def no_home():
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)
    work = isolated[0]
    assert [p.cwd for p in panes_for()[0]] == [str(work)] * 4
    assert [Path(p.cwd) for p in panes_for("--cwd", ".")[0]] == [work] * 4
