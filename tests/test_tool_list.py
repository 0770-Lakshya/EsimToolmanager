"""Tests for tool_list.py: the real tools.toml loads, and mistakes in the file give clear errors."""

import re
from pathlib import Path

import pytest

from esim_tool_manager.tool_list import ToolList, ToolListError, load_tool_list

# A small, correct tool list. Each "mistake" test below changes one line of it.
SMALL_TOOL_LIST = r"""
esim_version = "2.6"
supported_ubuntu_versions = ["24.04"]

[groups]
analog = ["ngspice"]

[tools.ngspice]
name = "Ngspice"
job = "Simulates circuits."
version_command = ["ngspice", "--version"]
version_pattern = 'ngspice-(\d+(?:\.\d+)?)'
minimum_version = "40"
apt_packages = ["ngspice"]
download_page = "https://ngspice.sourceforge.io/download.html"
"""

# Real version output, copied from fresh Ubuntu 24.04 and 26.04 Docker containers (9 Nov 2026).
REAL_OUTPUTS = [
    ("kicad", "9.0.8", "9.0.8"),
    ("ngspice", "** ngspice-42 : Circuit level simulation program", "42"),
    ("ngspice", "** ngspice-45.2 : Circuit level simulation program", "45.2"),
    ("ghdl", "GHDL 4.1.0 (Ubuntu 4.1.0+dfsg-0ubuntu2.1) [Dunoon edition]", "4.1.0"),
    ("ghdl", "GHDL 5.0.1 (Ubuntu 5.0.1+dfsg-1ubuntu1) [Dunoon edition]", "5.0.1"),
    ("verilator", "Verilator 5.020 2024-01-01 rev (Debian 5.020-1)", "5.020"),
    ("verilator", "Verilator 5.032 2025-01-01 rev (Debian 5.032-1)", "5.032"),
    ("iverilog", "Icarus Verilog version 12.0 (stable) ()", "12.0"),
]


def write_tools_file(tmp_path: Path, text: str) -> Path:
    """Write text to a tools.toml in pytest's temporary folder and return its path."""
    tools_file = tmp_path / "tools.toml"
    tools_file.write_text(text, encoding="utf-8")
    return tools_file


def load_with_change(tmp_path: Path, old_text: str, new_text: str) -> ToolList:
    """Load SMALL_TOOL_LIST after swapping old_text for new_text."""
    assert old_text in SMALL_TOOL_LIST, "test setup: the text to change was not found"
    return load_tool_list(write_tools_file(tmp_path, SMALL_TOOL_LIST.replace(old_text, new_text)))


# --- The real tools.toml ---


def test_real_tools_file_loads_without_mistakes() -> None:
    tool_list = load_tool_list()
    assert tool_list.esim_version == "2.6"
    assert "kicad" in tool_list.tools


def test_kicad_needs_version_9_and_the_ppa_on_ubuntu_24_04() -> None:
    kicad = load_tool_list().tools["kicad"]
    assert kicad.minimum_version_for("24.04") == "9"
    assert kicad.ubuntu_rules["24.04"].ppa == "kicad/kicad-9.0-releases"


def test_kicad_needs_only_version_8_on_ubuntu_25_04() -> None:
    kicad = load_tool_list().tools["kicad"]
    assert kicad.minimum_version_for("25.04") == "8"


def test_general_minimum_is_used_when_not_on_ubuntu() -> None:
    kicad = load_tool_list().tools["kicad"]
    assert kicad.minimum_version_for(None) == "8"


def test_tool_without_a_minimum_accepts_any_version() -> None:
    ngspice = load_tool_list().tools["ngspice"]
    assert ngspice.minimum_version_for("24.04") is None


def test_digital_group_lists_tools_in_file_order() -> None:
    names = [tool.name for tool in load_tool_list().tools_in_group("digital")]
    assert names == ["KiCad", "Ngspice", "GHDL", "Verilator", "Icarus Verilog"]


def test_unknown_group_gives_clear_error() -> None:
    with pytest.raises(ToolListError, match="Known groups: analog, digital"):
        load_tool_list().tools_in_group("digitl")


def test_ghdl_warns_about_the_mcode_backend() -> None:
    ghdl = load_tool_list().tools["ghdl"]
    assert ghdl.known_problems[0].if_output_contains == "mcode code generator"


@pytest.mark.parametrize(("tool_id", "real_output", "expected_version"), REAL_OUTPUTS)
def test_version_pattern_finds_the_version_in_real_output(
    tool_id: str, real_output: str, expected_version: str
) -> None:
    tool = load_tool_list().tools[tool_id]
    match = re.search(tool.version_pattern, real_output)
    assert match is not None
    assert match.group(1) == expected_version


# --- Mistakes in the file ---


def test_small_correct_file_loads(tmp_path: Path) -> None:
    # Proves that the tests below fail only because of the one line they change.
    tool_list = load_tool_list(write_tools_file(tmp_path, SMALL_TOOL_LIST))
    assert tool_list.tools["ngspice"].minimum_version == "40"


def test_missing_file_gives_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ToolListError, match="Cannot find the tool list"):
        load_tool_list(tmp_path / "no_such_file.toml")


def test_broken_toml_gives_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ToolListError, match="TOML mistake"):
        load_with_change(tmp_path, 'name = "Ngspice"', 'name = "Ngspice')


def test_missing_required_key_gives_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ToolListError, match="missing: download_page"):
        load_with_change(tmp_path, 'download_page = "https://ngspice.sourceforge.io/download.html"', "")


def test_misspelled_key_is_caught(tmp_path: Path) -> None:
    with pytest.raises(ToolListError, match="spelling mistake"):
        load_with_change(tmp_path, "minimum_version =", "minimum_verison =")


def test_command_written_as_one_string_is_caught(tmp_path: Path) -> None:
    with pytest.raises(ToolListError, match="must be a list of text"):
        load_with_change(tmp_path, '["ngspice", "--version"]', '"ngspice --version"')


def test_version_pattern_without_a_group_is_caught(tmp_path: Path) -> None:
    with pytest.raises(ToolListError, match="exactly one"):
        load_with_change(tmp_path, r"'ngspice-(\d+(?:\.\d+)?)'", r"'ngspice-\d+'")


def test_minimum_version_without_quotes_is_caught(tmp_path: Path) -> None:
    # Without quotes, TOML reads 5.10 as the number 5.1, which is a different version.
    with pytest.raises(ToolListError, match="in quotes"):
        load_with_change(tmp_path, 'minimum_version = "40"', "minimum_version = 5.10")


def test_group_naming_an_unknown_tool_is_caught(tmp_path: Path) -> None:
    with pytest.raises(ToolListError, match="unknown tools: kicad"):
        load_with_change(tmp_path, 'analog = ["ngspice"]', 'analog = ["ngspice", "kicad"]')
