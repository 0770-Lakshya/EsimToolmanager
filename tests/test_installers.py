"""Tests for installers.py. Nothing is installed for real: run_command is faked."""

import pytest

from esim_tool_manager import commands
from esim_tool_manager.commands import CommandResult
from esim_tool_manager.installers import (
    find_apt_update,
    make_install_plan,
    make_update_plan,
    refresh_package_list,
    run_install_plan,
)
from esim_tool_manager.system_info import SystemInfo
from esim_tool_manager.tool_list import load_tool_list

# SystemInfo's fields, in order: os_name, ubuntu_version, package_manager, is_root.
UBUNTU_24_04 = SystemInfo("linux", "24.04", "apt", is_root=False)
UBUNTU_26_04 = SystemInfo("linux", "26.04", "apt", is_root=False)
UBUNTU_26_04_AS_ROOT = SystemInfo("linux", "26.04", "apt", is_root=True)
WINDOWS = SystemInfo("windows", None, "winget", is_root=False)
MACOS = SystemInfo("macos", None, None, is_root=False)

TOOLS = load_tool_list().tools


def fake_run_command(
    monkeypatch: pytest.MonkeyPatch, failing_programs: tuple[str, ...] = ()
) -> list[list[str]]:
    """Replace run_command with a fake, and return the list it writes each command into.

    A command fails when any of its words is in failing_programs, like "update" or "ghdl-llvm".
    """
    commands_run: list[list[str]] = []

    def fake(command: list[str], timeout: float = 30, show_output: bool = False) -> CommandResult:
        commands_run.append(command)
        failed = any(word in failing_programs for word in command)
        return CommandResult(worked=not failed, output="", exit_code=1 if failed else 0)

    monkeypatch.setattr(commands, "run_command", fake)
    return commands_run


def test_ubuntu_plan_updates_first_then_installs_with_sudo() -> None:
    plan = make_install_plan(TOOLS["iverilog"], UBUNTU_26_04)
    assert plan.prepare_steps == [["sudo", "apt-get", "update"]]
    assert plan.install_step == ["sudo", "apt-get", "install", "-y", "iverilog"]
    assert plan.backup_step is None


def test_root_user_gets_no_sudo() -> None:
    plan = make_install_plan(TOOLS["iverilog"], UBUNTU_26_04_AS_ROOT)
    assert plan.install_step == ["apt-get", "install", "-y", "iverilog"]


def test_kicad_on_ubuntu_24_04_adds_the_ppa_before_installing() -> None:
    plan = make_install_plan(TOOLS["kicad"], UBUNTU_24_04)
    add_ppa = ["sudo", "add-apt-repository", "-y", "ppa:kicad/kicad-9.0-releases"]
    assert add_ppa in plan.prepare_steps


def test_kicad_on_ubuntu_26_04_needs_no_ppa() -> None:
    plan = make_install_plan(TOOLS["kicad"], UBUNTU_26_04)
    assert plan.prepare_steps == [["sudo", "apt-get", "update"]]


def test_ghdl_installs_llvm_and_keeps_gcc_as_backup() -> None:
    plan = make_install_plan(TOOLS["ghdl"], UBUNTU_26_04)
    assert plan.install_step[-1] == "ghdl-llvm"
    assert plan.backup_step[-1] == "ghdl-gcc"


def test_windows_uses_winget_when_the_tool_has_a_winget_id() -> None:
    plan = make_install_plan(TOOLS["kicad"], WINDOWS)
    assert plan.install_step[:2] == ["winget", "install"]
    assert plan.install_step[-2:] == ["--id", "KiCad.KiCad"]


def test_windows_tool_without_winget_id_must_be_installed_by_hand() -> None:
    plan = make_install_plan(TOOLS["ngspice"], WINDOWS)
    assert plan.install_step is None


def test_by_hand_plan_runs_nothing_and_gives_the_download_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands_run = fake_run_command(monkeypatch)
    result = run_install_plan(make_install_plan(TOOLS["verilator"], MACOS))
    assert not result.worked
    assert TOOLS["verilator"].download_page in result.message
    assert commands_run == []


def test_working_install_runs_every_step_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_run_command(monkeypatch)
    result = run_install_plan(make_install_plan(TOOLS["iverilog"], UBUNTU_26_04))
    assert result.worked
    assert commands_run == [
        ["sudo", "apt-get", "update"],
        ["sudo", "apt-get", "install", "-y", "iverilog"],
    ]


def test_failed_update_stops_before_installing(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_run_command(monkeypatch, failing_programs=("update",))
    result = run_install_plan(make_install_plan(TOOLS["iverilog"], UBUNTU_26_04))
    assert not result.worked
    assert "internet" in result.message
    assert len(commands_run) == 1


def test_ghdl_backup_is_used_when_llvm_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_run_command(monkeypatch, failing_programs=("ghdl-llvm",))
    result = run_install_plan(make_install_plan(TOOLS["ghdl"], UBUNTU_26_04))
    assert result.worked
    assert "backup" in result.message
    assert commands_run[-1][-1] == "ghdl-gcc"


def test_install_fails_when_backup_also_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_run_command(monkeypatch, failing_programs=("ghdl-llvm", "ghdl-gcc"))
    result = run_install_plan(make_install_plan(TOOLS["ghdl"], UBUNTU_26_04))
    assert not result.worked
    assert "Could not install GHDL" in result.message


def test_dry_run_prints_the_commands_and_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commands_run = fake_run_command(monkeypatch)
    result = run_install_plan(make_install_plan(TOOLS["ghdl"], UBUNTU_26_04), dry_run=True)
    printed = capsys.readouterr().out
    assert result.worked
    assert commands_run == []
    assert "Would run: sudo apt-get install -y ghdl-llvm" in printed
    assert "if that fails: sudo apt-get install -y ghdl-gcc" in printed


# --- update ---


def fake_apt_cache(monkeypatch: pytest.MonkeyPatch, versions: dict[str, tuple[str, str]]) -> None:
    """Pretend apt-cache policy knows these packages: name -> (installed, newest).

    The output has the same shape as the real one from Ubuntu.
    """

    def fake(command: list[str], timeout: float = 30, show_output: bool = False) -> CommandResult:
        package = command[-1]
        installed, newest = versions.get(package, ("(none)", "(none)"))
        output = f"{package}:\n  Installed: {installed}\n  Candidate: {newest}\n  Version table:\n"
        return CommandResult(worked=True, output=output, exit_code=0)

    monkeypatch.setattr(commands, "run_command", fake)


def test_update_plan_upgrades_only_installed_packages_with_sudo() -> None:
    plan = make_update_plan(TOOLS["ghdl"], UBUNTU_26_04)
    upgrade = ["sudo", "apt-get", "install", "--only-upgrade", "-y", "ghdl-llvm", "ghdl-gcc"]
    assert plan.install_step == upgrade
    assert plan.prepare_steps == []
    assert plan.action == "update"


def test_update_on_windows_must_be_done_by_hand(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_run_command(monkeypatch)
    result = run_install_plan(make_update_plan(TOOLS["kicad"], WINDOWS))
    assert not result.worked
    assert "can't be updated automatically" in result.message
    assert commands_run == []


def test_working_update_says_updated(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_run_command(monkeypatch)
    result = run_install_plan(make_update_plan(TOOLS["iverilog"], UBUNTU_26_04))
    assert result.worked
    assert result.message == "Icarus Verilog is updated."


def test_newer_version_in_apt_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_apt_cache(monkeypatch, {"iverilog": ("12.0-2build2", "12.0-3")})
    assert find_apt_update(TOOLS["iverilog"]) == "iverilog 12.0-2build2 to 12.0-3"


def test_newest_version_already_installed_means_no_update(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_apt_cache(monkeypatch, {"iverilog": ("12.0-2build2", "12.0-2build2")})
    assert find_apt_update(TOOLS["iverilog"]) is None


def test_package_that_is_not_installed_is_not_an_update(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_apt_cache(monkeypatch, {"iverilog": ("(none)", "12.0-2build2")})
    assert find_apt_update(TOOLS["iverilog"]) is None


def test_update_is_found_for_the_ghdl_backup_package(monkeypatch: pytest.MonkeyPatch) -> None:
    # ghdl-llvm is not installed, but ghdl-gcc is, and it has a newer version.
    fake_apt_cache(monkeypatch, {"ghdl-gcc": ("4.1.0-1", "4.1.0-2")})
    assert find_apt_update(TOOLS["ghdl"]) == "ghdl-gcc 4.1.0-1 to 4.1.0-2"


def test_refresh_runs_apt_get_update_once(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_run_command(monkeypatch)
    assert refresh_package_list(UBUNTU_26_04)
    assert commands_run == [["sudo", "apt-get", "update"]]


def test_failed_refresh_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_run_command(monkeypatch, failing_programs=("update",))
    assert not refresh_package_list(UBUNTU_26_04)


def test_refresh_does_nothing_without_apt(monkeypatch: pytest.MonkeyPatch) -> None:
    commands_run = fake_run_command(monkeypatch)
    assert refresh_package_list(WINDOWS)
    assert refresh_package_list(UBUNTU_26_04, dry_run=True)
    assert commands_run == []
