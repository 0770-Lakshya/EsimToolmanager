"""Tests for cli.py: what the user sees, and the exit codes. Outside programs are faked."""

import json
import shutil

import pytest

from esim_tool_manager import cli, commands
from esim_tool_manager.cli import (
    EXIT_NEEDS_ATTENTION,
    EXIT_OK,
    EXIT_TOOL_LIST_BROKEN,
    EXIT_WRONG_COMMAND,
    describe_system,
    install_tools,
    main,
    show_status,
    update_tools,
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


# --- status --json ---


def test_status_json_gives_each_tool_with_its_state(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_computer(monkeypatch, {"verilator": "Verilator 4.038 2020-07-11"})
    assert show_status(load_tool_list(), UBUNTU_24_04, as_json=True) == EXIT_NEEDS_ATTENTION
    report = json.loads(capsys.readouterr().out)
    assert report["system"]["ubuntu_version"] == "24.04"
    tools = {tool["id"]: tool for tool in report["tools"]}
    assert tools["verilator"]["state"] == "too_old"
    assert tools["verilator"]["found_version"] == "4.038"
    assert tools["kicad"]["state"] == "missing"
    assert tools["kicad"]["needed_version"] == "9"


# --- install ---

ICARUS_OUTPUT = "Icarus Verilog version 12.0 (stable) ()"


@pytest.fixture(autouse=True)
def fake_log(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Catch log lines in a list, so no test writes to the real ~/.esim folder."""
    log_lines: list[tuple] = []
    monkeypatch.setattr(cli, "write_action", lambda *line: log_lines.append(line))
    return log_lines


def fake_computer_that_installs(
    monkeypatch: pytest.MonkeyPatch, outputs: dict[str, str]
) -> list[list[str]]:
    """Like fake_computer, but an install command "installs" iverilog for real in the fake.

    Returns the list of install commands that were run.
    """
    fake_computer(monkeypatch, outputs)
    install_commands: list[list[str]] = []

    def fake_run_command(
        command: list[str], timeout: float = 30, show_output: bool = False
    ) -> CommandResult:
        if show_output:  # only installers.py shows output live, so this is an install step
            install_commands.append(command)
            if "iverilog" in command:
                outputs["iverilog"] = ICARUS_OUTPUT  # now which() finds it too
            return CommandResult(worked=True, output="", exit_code=0)
        program = command[0].removeprefix("/usr/bin/")
        return CommandResult(worked=True, output=outputs[program], exit_code=0)

    monkeypatch.setattr(commands, "run_command", fake_run_command)
    return install_commands


def test_unknown_tool_id_exits_with_2(capsys: pytest.CaptureFixture[str]) -> None:
    result = install_tools(load_tool_list(), UBUNTU_24_04, ["spice"], False, False)
    assert result == EXIT_WRONG_COMMAND
    assert "unknown tool spice" in capsys.readouterr().err


def test_ready_tool_is_not_installed_again(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    install_commands = fake_computer_that_installs(monkeypatch, {"iverilog": ICARUS_OUTPUT})
    assert install_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, True) == EXIT_OK
    assert "Already ready." in capsys.readouterr().out
    assert install_commands == []


def test_missing_tool_is_installed_logged_and_checked_again(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fake_log: list[tuple]
) -> None:
    install_commands = fake_computer_that_installs(monkeypatch, {})
    assert install_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, True) == EXIT_OK
    assert install_commands[-1] == ["sudo", "apt-get", "install", "-y", "iverilog"]
    assert "Check after install: Version 12.0 works with eSim." in capsys.readouterr().out
    assert fake_log == [("install", "iverilog", True, "Icarus Verilog is installed.")]


def test_dry_run_installs_nothing_and_logs_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fake_log: list[tuple]
) -> None:
    install_commands = fake_computer_that_installs(monkeypatch, {})
    assert install_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], True, False) == EXIT_OK
    assert "Would run: sudo apt-get install -y iverilog" in capsys.readouterr().out
    assert install_commands == []
    assert fake_log == []


def test_answering_no_skips_the_install(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    install_commands = fake_computer_that_installs(monkeypatch, {})
    monkeypatch.setattr("builtins.input", lambda question: "n")
    result = install_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, False)
    assert result == EXIT_NEEDS_ATTENTION
    assert "Skipped." in capsys.readouterr().out
    assert install_commands == []


def test_no_keyboard_counts_as_no(monkeypatch: pytest.MonkeyPatch) -> None:
    install_commands = fake_computer_that_installs(monkeypatch, {})

    def no_keyboard(question: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", no_keyboard)
    result = install_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, False)
    assert result == EXIT_NEEDS_ATTENTION
    assert install_commands == []


def test_tool_without_an_installer_shows_its_download_page(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_computer_that_installs(monkeypatch, {})
    result = install_tools(load_tool_list(), WINDOWS, ["ngspice"], False, True)
    assert result == EXIT_NEEDS_ATTENTION
    assert "https://ngspice.sourceforge.io/download.html" in capsys.readouterr().out


# --- update ---

OLD_ICARUS = "12.0-2build2"
NEW_ICARUS = "12.0-3"


def fake_computer_with_apt(
    monkeypatch: pytest.MonkeyPatch,
    outputs: dict[str, str],
    apt_versions: dict[str, tuple[str, str]],
    failing_words: tuple[str, ...] = (),
) -> list[list[str]]:
    """Like fake_computer, plus a fake apt: package name -> (installed, newest).

    An upgrade command makes the installed version the newest one. Returns the list of
    apt-get commands that were run. A command fails if any of its words is in failing_words.
    """
    fake_computer(monkeypatch, outputs)
    apt_commands: list[list[str]] = []

    def fake_run_command(
        command: list[str], timeout: float = 30, show_output: bool = False
    ) -> CommandResult:
        if command[:4] == ["env", "LC_ALL=C", "apt-cache", "policy"]:
            installed, newest = apt_versions.get(command[-1], ("(none)", "(none)"))
            output = f"{command[-1]}:\n  Installed: {installed}\n  Candidate: {newest}\n"
            return CommandResult(worked=True, output=output, exit_code=0)
        if show_output:  # an apt-get step from installers.py
            apt_commands.append(command)
            if any(word in failing_words for word in command):
                return CommandResult(worked=False, output="", exit_code=100)
            for package, (_, newest) in apt_versions.items():
                if package in command:
                    apt_versions[package] = (newest, newest)
            return CommandResult(worked=True, output="", exit_code=0)
        program = command[0].removeprefix("/usr/bin/")
        return CommandResult(worked=True, output=outputs[program], exit_code=0)

    monkeypatch.setattr(commands, "run_command", fake_run_command)
    return apt_commands


def test_update_upgrades_a_tool_with_a_newer_version(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fake_log: list[tuple]
) -> None:
    apt_versions = {"iverilog": (OLD_ICARUS, NEW_ICARUS)}
    apt_commands = fake_computer_with_apt(monkeypatch, {"iverilog": ICARUS_OUTPUT}, apt_versions)
    result = update_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, True)
    output = capsys.readouterr().out
    assert result == EXIT_OK
    assert "Newer version found: iverilog 12.0-2build2 to 12.0-3" in output
    assert "Check after update: Version 12.0 works with eSim." in output
    assert apt_commands == [
        ["sudo", "apt-get", "update"],
        ["sudo", "apt-get", "install", "--only-upgrade", "-y", "iverilog"],
    ]
    assert fake_log == [("update", "iverilog", True, "Icarus Verilog is updated.")]


def test_update_with_nothing_newer_only_refreshes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fake_log: list[tuple]
) -> None:
    apt_versions = {"iverilog": (NEW_ICARUS, NEW_ICARUS)}
    apt_commands = fake_computer_with_apt(monkeypatch, {"iverilog": ICARUS_OUTPUT}, apt_versions)
    result = update_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, True)
    assert result == EXIT_OK
    assert "No newer version in apt." in capsys.readouterr().out
    assert apt_commands == [["sudo", "apt-get", "update"]]
    assert fake_log == []


def test_update_of_a_missing_tool_says_to_install_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_computer_with_apt(monkeypatch, {}, {})
    result = update_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, True)
    assert result == EXIT_NEEDS_ATTENTION
    assert "To install it, run: esim-tm install iverilog" in capsys.readouterr().out


def test_update_dry_run_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fake_log: list[tuple]
) -> None:
    apt_versions = {"iverilog": (OLD_ICARUS, NEW_ICARUS)}
    apt_commands = fake_computer_with_apt(monkeypatch, {"iverilog": ICARUS_OUTPUT}, apt_versions)
    result = update_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], True, False)
    output = capsys.readouterr().out
    assert result == EXIT_OK
    assert "Would run: sudo apt-get update" in output
    assert "Would run: sudo apt-get install --only-upgrade -y iverilog" in output
    assert apt_commands == []
    assert fake_log == []


def test_update_stops_when_the_refresh_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    apt_versions = {"iverilog": (OLD_ICARUS, NEW_ICARUS)}
    apt_commands = fake_computer_with_apt(
        monkeypatch, {"iverilog": ICARUS_OUTPUT}, apt_versions, failing_words=("update",)
    )
    result = update_tools(load_tool_list(), UBUNTU_24_04, ["iverilog"], False, True)
    assert result == EXIT_NEEDS_ATTENTION
    assert "could not refresh" in capsys.readouterr().err
    assert apt_commands == [["sudo", "apt-get", "update"]]


def test_update_on_windows_gives_the_download_page(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_computer_with_apt(monkeypatch, {"verilator": "Verilator 5.020 2024-01-01"}, {})
    result = update_tools(load_tool_list(), WINDOWS, ["verilator"], False, True)
    assert result == EXIT_NEEDS_ATTENTION
    assert "can't be updated automatically" in capsys.readouterr().out


def test_update_command_runs_through_main(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    apt_versions = {"iverilog": (NEW_ICARUS, NEW_ICARUS)}
    fake_computer_with_apt(monkeypatch, {"iverilog": ICARUS_OUTPUT}, apt_versions)
    monkeypatch.setattr(cli, "find_system_info", lambda: UBUNTU_24_04)
    assert main(["update", "iverilog", "--yes"]) == EXIT_OK
    assert "No newer version in apt." in capsys.readouterr().out
