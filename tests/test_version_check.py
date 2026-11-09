"""Tests for version_check.py. They fake PATH and run_command, so no real tool is needed."""

import shutil

import pytest

from esim_tool_manager import commands
from esim_tool_manager.commands import CommandResult
from esim_tool_manager.system_info import SystemInfo
from esim_tool_manager.tool_list import load_tool_list
from esim_tool_manager.version_check import ToolState, check_tool, is_new_enough

TOOLS = load_tool_list().tools

# SystemInfo's fields, in order: os_name, ubuntu_version, package_manager, is_root.
UBUNTU_24_04 = SystemInfo("linux", "24.04", "apt", is_root=False)
UBUNTU_25_04 = SystemInfo("linux", "25.04", "apt", is_root=False)
WINDOWS = SystemInfo("windows", None, "winget", is_root=False)

# Real output, copied from fresh Ubuntu 24.04 and 26.04 Docker containers (9 Nov 2026).
GHDL_MCODE_OUTPUT = (
    "GHDL 4.1.0 (Ubuntu 4.1.0+dfsg-0ubuntu2.1) [Dunoon edition]\n"
    " Compiled with GNAT Version: 13.3.0\n"
    " static elaboration, mcode JIT code generator\n"
    "Written by Tristan Gingold.\n"
)
GHDL_LLVM_OUTPUT = (
    "GHDL 5.0.1 (Ubuntu 5.0.1+dfsg-1ubuntu1) [Dunoon edition]\n"
    " Compiled with GNAT Version: 14.2.0\n"
    " llvm 19.1.7 code generator\n"
)
NGSPICE_OUTPUT = "******\n** ngspice-42 : Circuit level simulation program\n"


def fake_computer(
    monkeypatch: pytest.MonkeyPatch,
    installed: dict[str, str],
    output: str = "",
    exit_code: int | None = 0,
) -> list[list[str]]:
    """Pretend some programs are on PATH, and that running any of them prints `output`.

    installed maps a program name to its full path, like {"verilator": "/usr/bin/verilator"}.
    Returns a list that fills up with every command that gets run.
    """
    commands_run: list[list[str]] = []

    def fake_which(program: str, path: str | None = None) -> str | None:
        # path is only given when searching windows_folders. Those are tested separately.
        return installed.get(program) if path is None else None

    def fake_run_command(command: list[str], timeout: float = 30) -> CommandResult:
        commands_run.append(command)
        return CommandResult(worked=exit_code == 0, output=output, exit_code=exit_code)

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(commands, "run_command", fake_run_command)
    return commands_run


# --- The 3 basic cases: works, missing, too old ---


def test_new_enough_verilator_is_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_computer(
        monkeypatch,
        {"verilator": "/usr/bin/verilator"},
        "Verilator 5.020 2024-01-01 rev (Debian 5.020-1)\n",
    )
    check = check_tool(TOOLS["verilator"], UBUNTU_24_04)
    assert check.state == ToolState.OK
    assert check.found_version == "5.020"
    assert check.needed_version == "5.0"
    assert check.found_at == "/usr/bin/verilator"
    # It runs the exact program it found, with the arguments from tools.toml.
    assert commands_run == [["/usr/bin/verilator", "--version"]]


def test_missing_tool_is_reported_and_nothing_is_run(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_computer(monkeypatch, installed={})
    check = check_tool(TOOLS["verilator"], UBUNTU_24_04)
    assert check.state == ToolState.MISSING
    assert check.found_at is None
    assert commands_run == []


def test_old_verilator_is_reported_as_too_old(monkeypatch: pytest.MonkeyPatch) -> None:
    # Verilator 4 is what Ubuntu 22.04 ships.
    fake_computer(monkeypatch, {"verilator": "/usr/bin/verilator"}, "Verilator 4.038 2020-07-11\n")
    check = check_tool(TOOLS["verilator"], UBUNTU_24_04)
    assert check.state == ToolState.TOO_OLD
    assert check.message == "Version 4.038 is too old. eSim needs 5.0 or newer."


# --- The minimum depends on the Ubuntu version (from tools.toml) ---


def test_kicad_7_is_too_old_on_ubuntu_24_04(monkeypatch: pytest.MonkeyPatch) -> None:
    # Ubuntu 24.04's own KiCad is 7. eSim needs 9 there, from the PPA.
    fake_computer(monkeypatch, {"kicad-cli": "/usr/bin/kicad-cli"}, "7.0.11\n")
    check = check_tool(TOOLS["kicad"], UBUNTU_24_04)
    assert check.state == ToolState.TOO_OLD
    assert check.needed_version == "9"


def test_kicad_8_is_fine_on_ubuntu_25_04(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_computer(monkeypatch, {"kicad-cli": "/usr/bin/kicad-cli"}, "8.0.9\n")
    check = check_tool(TOOLS["kicad"], UBUNTU_25_04)
    assert check.state == ToolState.OK
    assert check.needed_version == "8"


def test_ngspice_without_a_minimum_accepts_any_version(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_computer(monkeypatch, {"ngspice": "/usr/bin/ngspice"}, NGSPICE_OUTPUT)
    check = check_tool(TOOLS["ngspice"], UBUNTU_24_04)
    assert check.state == ToolState.OK
    assert check.found_version == "42"
    assert check.needed_version is None


# --- Found, but something is wrong ---


def test_ghdl_with_mcode_backend_is_a_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_computer(monkeypatch, {"ghdl": "/usr/bin/ghdl"}, GHDL_MCODE_OUTPUT)
    check = check_tool(TOOLS["ghdl"], UBUNTU_24_04)
    assert check.state == ToolState.PROBLEM
    assert "mcode" in check.message
    assert "ghdl-llvm" in check.message  # the message tells the user what to do


def test_ghdl_with_llvm_backend_is_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_computer(monkeypatch, {"ghdl": "/usr/bin/ghdl"}, GHDL_LLVM_OUTPUT)
    assert check_tool(TOOLS["ghdl"], UBUNTU_24_04).state == ToolState.OK


def test_error_exit_code_is_ignored_when_a_version_is_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_computer(
        monkeypatch,
        {"iverilog": "/usr/bin/iverilog"},
        "Icarus Verilog version 12.0 (stable) ()\niverilog: no source files.\n",
        exit_code=1,
    )
    check = check_tool(TOOLS["iverilog"], UBUNTU_24_04)
    assert check.state == ToolState.OK
    assert check.found_version == "12.0"


def test_program_that_does_not_answer_is_a_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    slow_message = "'ngspice' did not finish within 30 seconds, so it was stopped."
    fake_computer(monkeypatch, {"ngspice": "/usr/bin/ngspice"}, slow_message, exit_code=None)
    check = check_tool(TOOLS["ngspice"], UBUNTU_24_04)
    assert check.state == ToolState.PROBLEM
    assert check.message == slow_message


def test_output_without_a_version_is_a_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_computer(monkeypatch, {"verilator": "/usr/bin/verilator"}, "\nSegmentation fault\n")
    check = check_tool(TOOLS["verilator"], UBUNTU_24_04)
    assert check.state == ToolState.PROBLEM
    assert check.message == "Found, but could not read a version from: Segmentation fault"


# --- Windows ---


def test_windows_finds_ngspice_con_in_the_spice64_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_computer(monkeypatch, installed={}, output=NGSPICE_OUTPUT)
    spice_path = r"C:\Spice64\bin\ngspice_con.exe"

    def fake_which(program: str, path: str | None = None) -> str | None:
        # Not on PATH, but present in the folder that tools.toml lists.
        found = path is not None and program == "ngspice_con" and r"C:\Spice64\bin" in path
        return spice_path if found else None

    monkeypatch.setattr(shutil, "which", fake_which)
    check = check_tool(TOOLS["ngspice"], WINDOWS)
    assert check.state == ToolState.OK
    assert check.found_at == spice_path
    assert commands_run == [[spice_path, "--version"]]


def test_windows_folders_are_not_searched_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    folders_searched: list[str] = []

    def fake_which(program: str, path: str | None = None) -> str | None:
        if path is not None:
            folders_searched.append(path)
        return None

    monkeypatch.setattr(shutil, "which", fake_which)
    assert check_tool(TOOLS["kicad"], UBUNTU_24_04).state == ToolState.MISSING
    assert folders_searched == []


# --- Comparing versions as numbers ---


@pytest.mark.parametrize(
    ("found_version", "needed_version", "expected"),
    [
        ("9.0.8", "9", True),
        ("10.0", "9", True),  # as text, "10.0" < "9". As numbers, 10 > 9.
        ("8.0.9", "9", False),
        ("5.020", "5.0", True),
        ("5.002", "5.020", False),  # 2 < 20, even with the leading zeros
        ("45", "45.0", True),  # the missing part counts as 0
        ("45.2", "45", True),
        ("1.0", None, True),  # no minimum: anything is fine
    ],
)
def test_versions_are_compared_as_numbers(
    found_version: str, needed_version: str | None, expected: bool
) -> None:
    assert is_new_enough(found_version, needed_version) is expected
