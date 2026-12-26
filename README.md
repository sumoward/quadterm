# quadterm

Four live terminals in a framed 2x2 grid, written in Python with
[Textual](https://textual.textualize.io/). One `pip install`, one command, on Windows and Linux.

```
╭─ 1 · pane 1 ──────────────╮╭─ 2 · pane 2 ──────────────╮
│                           ││                           │
╰───────────────── copilot ─╯╰───────────────── copilot ─╯
╭─ 3 · pane 3 ──────────────╮╭─ 4 · pane 4 ──────────────╮
│                           ││                           │
╰───────────────── copilot ─╯╰───────────────── copilot ─╯
 Ctrl+B then  1-4 pane · arrows move · z zoom · r restart · b broadcast · ? help · q quit
```

- Each pane is a real terminal running its own program: a shell, an editor, a log tail.
- With no settings, every pane starts
  [GitHub Copilot CLI](https://github.com/features/copilot/cli) (`copilot`), or your shell if
  Copilot CLI is not installed.
- Panes open in your home folder unless you [choose another](#choosing-where-panes-open).
- Choose what each pane runs with a small `quadterm.toml` file or command line options.
- Zoom a pane, restart it, scroll its history, or type into all four at once.

It is a plain four-way terminal, not an agent system: the panes do not talk to each other.

## Contents

- [Requirements](#requirements)
- [Install](#install)
- [Quick start](#quick-start)
- [Keys and mouse](#keys-and-mouse)
- [Command line](#command-line)
- [Choosing where panes open](#choosing-where-panes-open)
- [Configuration: quadterm.toml](#configuration-quadtermtoml)
- [GitHub Copilot CLI](#github-copilot-cli)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)
- [Development](#development)
- [Publishing to PyPI](#publishing-to-pypi)

## Requirements

- Python 3.9 or later.
- Windows 10 version 1809 or later, or Linux (including Windows Subsystem for Linux).
- A terminal window. On Windows, Windows Terminal is recommended.

No compiler and no administrator rights are needed. pip installs the Python packages quadterm
depends on.

## Install

Type the commands in lower case.

### Windows (PowerShell)

```powershell
py -m pip install quadterm
py -m quadterm
```

`quadterm` on its own also works if Python's `Scripts` folder is on your `PATH`.

### Linux and Windows Subsystem for Linux

```bash
python3 -m venv ~/.venvs/quadterm
~/.venvs/quadterm/bin/pip install quadterm
~/.venvs/quadterm/bin/quadterm
```

If the first command fails on Ubuntu or Debian, install the `venv` module with
`sudo apt install python3-venv` (this step does need administrator rights).

Windows and WSL are separate systems. Install quadterm in the one whose programs and files you want
in the panes.

### Install from GitHub

If pip reports `No matching distribution found for quadterm` (it has not been released on PyPI yet),
or you want the latest code, replace the word `quadterm` after `pip install` with this address:

```
https://github.com/sumoward/quadterm/archive/refs/heads/main.zip
```

### Upgrade and remove

```bash
python -m pip install --upgrade quadterm
python -m pip uninstall quadterm
```

Use the same Python as for the install: `py` on Windows, `~/.venvs/quadterm/bin/python` on Linux.

## Quick start

1. Open a terminal and run `quadterm`. The panes open in your home folder; to open them in the
   folder you are in, run `quadterm --cwd .`
2. Four panes open. Pane 1 has the focus, shown by the heavier claret frame.
3. Type as you would in any terminal.
4. Press **Ctrl+B**, let go, then `2` to move to pane 2.
5. Press **Ctrl+B**, then `z` to zoom the pane, and the same again to return to the grid.
6. Press **Ctrl+B**, then `q` to quit.

## Keys and mouse

Everything you type goes to the focused pane, including Ctrl+C and Ctrl+Q. To control quadterm,
press **Ctrl+B**, let go, then:

| Key | Action |
| --- | --- |
| `1` `2` `3` `4` | go to a pane |
| arrow keys | move between panes |
| `Tab` or `o` | next pane |
| `z` | zoom the pane, or back to the grid |
| `r` | restart the pane's program |
| `b` | broadcast: type into all four panes (again to stop) |
| `PageUp` `PageDown` | scroll the pane's history |
| `Ctrl+B` | send Ctrl+B to the pane |
| `?` | help |
| `q` | quit, ending all four programs |

`Esc` cancels after Ctrl+B. The bar at the bottom shows when quadterm is waiting for a command key,
when broadcast or zoom is on, and which config file is in use.

| Mouse | Action |
| --- | --- |
| click | select a pane |
| wheel | scroll the pane's history |
| Shift + drag | select text (in most terminals) |

Programs that ask for the mouse, such as editors and `htop`, receive clicks, drags and the wheel.

When a program ends, its frame shows `exited` and the status code; press **Enter** in that pane to
start it again.

## Command line

```bash
quadterm                                  # copilot in all four panes, or your shell
quadterm --shell                          # your shell in all four
quadterm --copilot                        # copilot in all four
quadterm --command "python"               # one command in all four
quadterm --pane 2="git log" --pane 4=htop # change single panes
quadterm --config ~/work/quadterm.toml    # use a particular config file
quadterm --cwd ~/projects                 # open all four panes in this folder
quadterm --init-config                    # create your settings file and show where it is
quadterm --version
quadterm --help
```

`--command`, `--shell` and `--copilot` replace the commands from the config file; `--pane` is applied
last. `--cwd` replaces every folder set in the config file. Only one of `--command`, `--shell` and `--copilot` can be given.

## Choosing where panes open

Panes open in your home folder: `C:\Users\<you>` on Windows, `/home/<you>` on Linux. To change that
for good:

1. Run `quadterm --init-config` (on Windows, `py -m quadterm --init-config`; on Linux with the venv
   install, `~/.venvs/quadterm/bin/quadterm --init-config`). It creates a starter settings file and
   prints its exact path. An existing file is left as it is.
2. Open that file:

   - Windows: `notepad "$env:APPDATA\quadterm\quadterm.toml"` in PowerShell. If the command printed
     a different path, open that one.
   - Linux and WSL: `nano ~/.config/quadterm/quadterm.toml`

3. Remove the `#` in front of the `cwd` line near the top and put your folder there:

   ```toml
   cwd = 'C:\Users\brian\projects'
   ```

   On Linux that is, for example, `cwd = "~/projects"`.

4. Save and start quadterm again.

To give one pane a different folder, set `cwd` under its `[[pane]]`. For a single run, use
`quadterm --cwd DIR`.

## Configuration: quadterm.toml

quadterm reads the first of these that exists:

1. the file given with `--config`
2. `quadterm.toml` in the folder you start from
3. `quadterm.toml` in your user config folder: `%APPDATA%\quadterm\` on Windows,
   `~/.config/quadterm/` on Linux

Files are not merged.

> **A `quadterm.toml` in the current folder runs the commands written in it.** Look at it before you
> start quadterm in a folder you did not create.

### Format

The file holds an optional `cwd` line for all panes, then up to four `[[pane]]` tables, filling the
grid in this order: top left, top right, bottom left, bottom right.

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | string | `pane 1` to `pane 4` | title on the frame |
| `command` | string | `copilot` | command to run; runs your shell if it is `copilot` and that is not installed |
| `cwd` | string | the top-level `cwd`, else your home folder | folder the pane opens in |

The top-level `cwd` must come before the first `[[pane]]`. In any `cwd`, `~` and environment
variables work, and a relative path starts at the config file's folder.

Every key is optional, and panes you leave out use the defaults. Unknown keys are reported as errors,
so typing mistakes do not pass silently. Commands run through `cmd.exe` on Windows and `/bin/sh`
elsewhere.

### Examples

Copilot CLI in two projects, with a shell-style tool in each of the other panes (Linux):

```toml
[[pane]]
name = "api"
command = "copilot"
cwd = "~/code/api"

[[pane]]
name = "web"
command = "copilot"
cwd = "~/code/web"

[[pane]]
name = "logs"
command = "tail -f app.log"
cwd = "~/code/api"

[[pane]]
name = "git"
command = "bash"
cwd = "~/code/web"
```

PowerShell beside Copilot CLI (Windows). Single quotes keep backslashes as they are:

```toml
[[pane]]
name = "copilot"
cwd = 'C:\code\api'

[[pane]]
name = "powershell"
command = "powershell -NoLogo"
cwd = 'C:\code\api'
```

There is also [an example file](https://github.com/sumoward/quadterm/blob/main/quadterm.example.toml)
to copy.

## GitHub Copilot CLI

Copilot CLI is optional and installed separately. It needs a GitHub account with Copilot access.

1. Install it:
   - Windows: `winget install GitHub.Copilot`
   - Any system with Node.js: `npm install -g @github/copilot`
2. Open a new terminal and check that `copilot --version` works.
3. Start `quadterm`. In one pane, type `/login` and follow the instructions.

Each pane is a separate Copilot CLI session. quadterm does not read, store or send your sign-in; it
only runs the program. For installation problems see the
[Copilot CLI documentation](https://docs.github.com/copilot/how-tos/copilot-cli).

## Troubleshooting

| What you see | What to do |
| --- | --- |
| `quadterm` is not recognized, or command not found | Use `py -m quadterm` on Windows, or the full path `~/.venvs/quadterm/bin/quadterm` on Linux. |
| `error: externally-managed-environment` | Install into a virtual environment, as in the Linux steps above. |
| A pane says `(copilot not installed)` | Install Copilot CLI, then open a new terminal so `PATH` is updated, and start quadterm again. |
| `could not start`, `not found` or `is not recognized` in a pane | The command or the `cwd` folder was not found. Check the spelling in `quadterm.toml`. |
| Panes open in your home folder, not your project | Set `cwd`, or use `--cwd .`. See [Choosing where panes open](#choosing-where-panes-open). |
| Your config is ignored | The bottom bar shows the file in use. Check the folder you started from, or pass `--config`. |
| `quadterm: run me in an interactive terminal` | Start it from a terminal window, not from a script with redirected input or output. |
| Ctrl+B does nothing inside tmux | tmux uses Ctrl+B too: press it twice to pass it to quadterm. |
| Colours look wrong | Use a terminal with 24-bit colour, such as Windows Terminal. |
| You cannot select text | Hold Shift while dragging. |

To report a problem, open an [issue](https://github.com/sumoward/quadterm/issues) with your
operating system, terminal, `python --version` and `quadterm --version`.

## Limitations

- This is a compact terminal emulator. Ordinary shells, editors and full-screen tools work, but
  images, clickable links and clipboard requests from programs are not passed through.
- A program that prints a very large amount of text takes noticeably longer to finish than in a
  native terminal. The other panes stay usable meanwhile.
- Some key combinations, mostly with Alt or Ctrl+Shift, cannot be told apart by every terminal.
- The layout is fixed at four panes. There are no tabs, detach or saved sessions.
- macOS is expected to work but is not tested.

## Development

```bash
git clone https://github.com/sumoward/quadterm.git
cd quadterm
python -m pip install -e ".[dev]"
python -m pytest
ruff check . && ruff format --check .
python -m build            # writes dist/quadterm-<version>.tar.gz and .whl
```

The tests start real child processes through a pseudo terminal on Linux and ConPTY on Windows. CI
runs them on both with Python 3.9, 3.12 and 3.13.

## Publishing to PyPI

Nothing is published automatically. When the owner decides to publish:

1. Set the version in `src/quadterm/__init__.py` and merge it.
2. Build and check from a clean checkout of `main`:

   ```bash
   python -m pip install build twine
   python -m build
   python -m twine check --strict dist/*
   ```

3. Optionally rehearse on TestPyPI, which needs its own account and token:

   ```bash
   python -m twine upload --repository testpypi dist/*
   ```

4. Upload with a PyPI API token (user name `__token__`, the token as the password):

   ```bash
   python -m twine upload dist/*
   ```

A published version number cannot be reused.

## Licence

MIT. quadterm depends on Textual (MIT), pyte (LGPL-3.0), wcwidth (MIT), platformdirs (MIT) and, on
Windows, pywinpty (MIT), which pip installs as separate packages.
