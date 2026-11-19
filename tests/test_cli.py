"""Tests for cli.py: what the user sees, and the exit codes. Outside programs are faked."""

import shutil

import pytest

from esim_tool_manager import cli, commands
from esim_tool_manager.cli import (
    EXIT_NEEDS_ATTENTION,
    EXIT_OK,
    EXIT_TOOL_LIST_BROKEN,
    describe_system,
    main,
    show_status,
)
from esim_tool_manager.commands import CommandResult
from esim_tool_manager.system_info import SystemInfo
from esim_tool_manager.tool_list import ToolListError, load_tool_list

# SystemInfo's fields, in order: os_name, ubuntu_version, package_manager, is_root.
UBUNTU_22_04 = SystemInfo("linux", "22.04", "apt", is_root=False)
UBUNTU_24_04 = SystemInfo("linux", "24.04", "apt", is_root=False)
UBUNTU_25_04 = SystemInfo("linux", "25.04", "apt", is_root=False)
WINDOWS = SystemInfo("windows", None, "winget", is_root=False)
MACOS = SystemInfo("macos", None, None, is_root=False)

# What each program prints, from fresh Ubuntu containers (9 Nov 2026).
EVERY_TOOL_READY = {
    "kicad-cli": "9.0.8",
    "ngspice": "** ngspice-42 : Circuit level simulation program",
    "ghdl": "GHDL 5.0.1 (Ubuntu 5.0.1+dfsg-1ubuntu1) [Dunoon edition]\n llvm 19.1.7 code generator",
    "verilator": "Verilator 5.020 2024-01-01 rev (Debian 5.020-1)",
    "iverilog": "Icarus Verilog version 12.0 (stable) ()",
}


def fake_computer(monkeypatch: pytest.MonkeyPatch, outputs: dict[str, str]) -> None:
    """Pretend the programs in `outputs` are installed in /usr/bin.

    outputs maps a program name to what its version command prints.
    """

    def fake_which(program: str, path: str | None = None) -> str | None:
        return f"/usr/bin/{program}" if program in outputs and path is None else None

    def fake_run_command(command: list[str], timeout: float = 30) -> CommandResult:
        program = command[0].removeprefix("/usr/bin/")
        return CommandResult(worked=True, output=outputs[program], exit_code=0)

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(commands, "run_command", fake_run_command)


def table_line(output: str, tool_name: str) -> str:
    """Return the status table line for one tool. (The "What to do" line has a ":" instead.)"""
    return next(line for line in output.splitlines() if line.startswith(f"  {tool_name} "))


# --- list ---


def test_list_shows_every_tool_and_both_groups(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list"]) == EXIT_OK
    output = capsys.readouterr().out
    assert "Tools that eSim 2.6 needs:" in output
    for tool in load_tool_list().tools.values():
        assert tool.name in output
    assert "digital: kicad, ngspice, ghdl, verilator, iverilog" in output


# --- status ---


def test_status_with_every_tool_ready_exits_with_0(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_computer(monkeypatch, EVERY_TOOL_READY)
    assert show_status(load_tool_list(), UBUNTU_24_04) == EXIT_OK
    output = capsys.readouterr().out
    assert "System: Ubuntu 24.04 (package manager: apt)" in output
    assert "5 of 5 tools are ready." in output
    assert "What to do:" not in output


def test_status_with_missing_and_old_tools_exits_with_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_computer(monkeypatch, {"verilator": "Verilator 4.038 2020-07-11"})
    assert show_status(load_tool_list(), UBUNTU_24_04) == EXIT_NEEDS_ATTENTION
    output = capsys.readouterr().out
    assert table_line(output, "Verilator") == "  Verilator       TOO OLD   4.038     5.0 or newer"
    assert table_line(output, "KiCad") == "  KiCad           MISSING   -         9 or newer"
    assert "  KiCad: Not found on this computer." in output
    assert "    Download page: https://www.kicad.org/download/" in output
    assert "0 of 5 tools are ready." in output


def test_needed_column_follows_the_ubuntu_version(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The same missing KiCad needs version 9 on 24.04, but only 8 on 25.04 (from tools.toml).
    fake_computer(monkeypatch, {})
    show_status(load_tool_list(), UBUNTU_25_04)
    assert table_line(capsys.readouterr().out, "KiCad").endswith("8 or newer")


def test_status_command_runs_through_main(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_computer(monkeypatch, EVERY_TOOL_READY)
    # Replace it inside cli, because cli looks up find_system_info in its own names.
    monkeypatch.setattr(cli, "find_system_info", lambda: UBUNTU_24_04)
    assert main(["status"]) == EXIT_OK
    assert "5 of 5 tools are ready." in capsys.readouterr().out


# --- What the system line says ---


def test_supported_ubuntu_gets_no_warning() -> None:
    assert describe_system(UBUNTU_24_04, load_tool_list()) == [
        "System: Ubuntu 24.04 (package manager: apt)"
    ]


def test_old_ubuntu_gets_a_warning_with_the_supported_versions() -> None:
    lines = describe_system(UBUNTU_22_04, load_tool_list())
    assert lines[0] == "System: Ubuntu 22.04 (package manager: apt)"
    assert "supports only Ubuntu 24.04, 25.04, 26.04" in lines[1]


def test_windows_gets_no_warning() -> None:
    assert describe_system(WINDOWS, load_tool_list()) == [
        "System: Windows (package manager: winget)"
    ]


def test_macos_is_told_that_tools_cannot_be_installed() -> None:
    lines = describe_system(MACOS, load_tool_list())
    assert lines[0] == "System: macOS (package manager: none found)"
    assert "Tools can be checked, but not installed." in lines[1]


# --- Errors ---


def test_broken_tools_file_gives_a_clear_error_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def load_broken_tool_list() -> None:
        raise ToolListError("tools.toml has a TOML mistake: line 3")

    monkeypatch.setattr(cli, "load_tool_list", load_broken_tool_list)
    assert main(["status"]) == EXIT_TOOL_LIST_BROKEN
    assert capsys.readouterr().err == "Error: tools.toml has a TOML mistake: line 3\n"


def test_no_command_shows_usage_and_exits_with_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main([])
    assert stopped.value.code == 2
    assert "usage: esim-tm" in capsys.readouterr().err
