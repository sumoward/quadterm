"""The README is also the PyPI project page, so what it promises is checked here."""

import re
import shlex
from pathlib import Path

import pytest

from quadterm import cli, config
from quadterm.app import HELP

README = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")


def blocks(language):
    return re.findall(rf"^```{language}\n(.*?)^```", README, re.M | re.S)


@pytest.mark.parametrize("text", blocks("toml"))
def test_toml_examples_load(tmp_path, text):
    path = tmp_path / "quadterm.toml"
    path.write_text(text, encoding="utf-8")
    assert len(config.load_config(path)) == 4


def test_command_line_examples_parse():
    block = next(b for b in blocks("bash") if b.startswith("quadterm "))
    for line in block.splitlines():
        argv = shlex.split(line, comments=True)[1:]
        if argv not in (["--version"], ["--help"]):
            cli.parser().parse_args(argv)


def test_every_option_is_documented():
    for action in cli.parser()._actions:
        assert action.option_strings[-1] in README


def test_key_table_matches_the_in_app_help():
    for key in ("z", "r", "b", "q", "PageUp", "Ctrl+B"):
        assert key in HELP and f"`{key}`" in README


def test_links_work_from_the_pypi_page():
    for target in re.findall(r"\]\(([^)]+)\)", README):
        assert target.startswith(("https://", "#")), target


def test_contents_links_point_at_headings():
    headings = re.findall(r"^#{2,3} (.+)$", README, re.M)
    anchors = {re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-") for h in headings}
    assert set(re.findall(r"\]\(#([^)]+)\)", README)) <= anchors
