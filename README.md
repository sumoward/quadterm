# quadterm

Four live terminals in a 2x2 grid, in one pure-Python program (built on
[Textual](https://textual.textualize.io/)). Each pane runs the command you set. With no settings,
each pane starts [GitHub Copilot CLI](https://github.com/features/copilot/cli) (`copilot`), or your
shell if Copilot CLI is not installed.

It is a plain four-way terminal, not an agent system: the panes are independent.

```
╭─ 1 · pane 1 ──────────────╮╭─ 2 · pane 2 ──────────────╮
│                           ││                           │
╰───────────────── copilot ─╯╰───────────────── copilot ─╯
╭─ 3 · pane 3 ──────────────╮╭─ 4 · pane 4 ──────────────╮
│                           ││                           │
╰───────────────── copilot ─╯╰───────────────── copilot ─╯
 Ctrl+B then  1-4 pane · arrows move · z zoom · r restart · b broadcast · ? help · q quit
```

You need Python 3.9 or later. No administrator rights or compiler are needed.

## Install and run

quadterm is not on PyPI yet, so install it straight from GitHub. Type the commands in lower case.

**Windows** (PowerShell, Windows 10 version 1809 or later):

```powershell
py -m pip install https://github.com/sumoward/quadterm/archive/refs/heads/main.zip
py -m quadterm
```

`quadterm` on its own also works if Python's `Scripts` folder is on your `PATH`.

**Linux** (including Windows Subsystem for Linux):

```bash
python3 -m venv ~/.venvs/quadterm
~/.venvs/quadterm/bin/pip install https://github.com/sumoward/quadterm/archive/refs/heads/main.zip
~/.venvs/quadterm/bin/quadterm
```

If the first command fails on Ubuntu or Debian, the `venv` module is missing
(`sudo apt install python3-venv`, which does need administrator rights).

Once it is published to PyPI, `pip install quadterm` replaces the long address.

To use Copilot CLI in the panes, install it and sign in separately
(`winget install GitHub.Copilot` on Windows, or `npm install -g @github/copilot`).

## Keys

Everything you type goes to the focused pane, including Ctrl+C and Ctrl+Q. To control quadterm,
press **Ctrl+B**, let go, then:

| Key | Action |
| --- | --- |
| `1` `2` `3` `4` | go to a pane |
| arrows | move between panes |
| `Tab` or `o` | next pane |
| `z` | zoom the pane, or back to the grid |
| `r` | restart the pane |
| `b` | broadcast: type into all four panes (press again to stop) |
| `PageUp` `PageDown` | scroll the pane's history |
| `Ctrl+B` | send Ctrl+B to the pane |
| `?` | help |
| `q` | quit (ends all four programs) |

Clicking a pane selects it and the mouse wheel scrolls it. To select text, most terminals need
Shift held while you drag. When a program ends, press Enter in its pane to start it again.

## Choosing what each pane runs

On the command line:

```bash
quadterm                                  # copilot in all four, or your shell
quadterm --shell                          # your shell in all four
quadterm --command "python"               # one command in all four
quadterm --pane 2="git log" --pane 4=htop # change single panes
```

Or in a `quadterm.toml` file, read from the folder you start in, otherwise from your user config
folder (`%APPDATA%\quadterm\` on Windows, `~/.config/quadterm/` on Linux). `--config PATH` reads
another file. See [`quadterm.example.toml`](quadterm.example.toml):

```toml
[[pane]]
name = "api"
command = "copilot"
cwd = "~/code/api"

[[pane]]
name = "logs"
command = "tail -f app.log"
```

Entries fill the grid from top left to bottom right. All keys are optional, and panes you leave out
run the default. A relative `cwd` starts at the folder holding the file. Commands run through
`cmd.exe` on Windows and `/bin/sh` elsewhere.

> A `quadterm.toml` in the current folder runs the commands written in it. Look at it before you
> start quadterm in a folder you did not create.

## Limits

- This is a compact terminal emulator. Ordinary shells, editors and full-screen tools work, but
  images, clickable links and clipboard requests from programs are not passed through.
- Some key combinations, mostly with Alt or Ctrl+Shift, cannot be told apart by every terminal.
- macOS is expected to work but is not tested.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest
ruff check . && ruff format --check .
python -m build            # writes dist/quadterm-<version>.tar.gz and .whl
```

## Publishing to PyPI

Nothing is published automatically. When the owner decides to publish:

1. Set the version in `src/quadterm/__init__.py` and merge it.
2. Build and check from a clean checkout of `main`:

   ```bash
   python -m pip install build twine
   rm -rf dist
   python -m build
   python -m twine check --strict dist/*
   ```

3. Upload with a PyPI API token (user name `__token__`, the token as the password):

   ```bash
   python -m twine upload dist/*
   ```

A published version number cannot be reused.

## Licence

MIT. quadterm depends on Textual (MIT), pyte (LGPL-3.0), platformdirs (MIT) and, on Windows,
pywinpty (MIT), which pip installs as separate packages.
