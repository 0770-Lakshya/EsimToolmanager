"""Tests for system_info.py. They fake the OS, /etc/os-release and PATH, so they run anywhere."""

import os
import platform
import shutil

import pytest

from esim_tool_manager.system_info import (
    SystemInfo,
    find_system_info,
    is_running_as_root,
    is_supported_ubuntu,
)
from esim_tool_manager.tool_list import load_tool_list

# The real lines from /etc/os-release that matter to us (fresh Docker containers, 9 Nov 2026).
UBUNTU_24_04 = {"ID": "ubuntu", "VERSION_ID": "24.04", "PRETTY_NAME": "Ubuntu 24.04.3 LTS"}
UBUNTU_26_04 = {"ID": "ubuntu", "VERSION_ID": "26.04", "PRETTY_NAME": "Ubuntu 26.04 LTS"}
DEBIAN_12 = {"ID": "debian", "VERSION_ID": "12", "PRETTY_NAME": "Debian GNU/Linux 12"}
LINUX_MINT_22 = {"ID": "linuxmint", "ID_LIKE": "ubuntu debian", "VERSION_ID": "22"}


def pretend_to_be(
    monkeypatch: pytest.MonkeyPatch,
    system_name: str,
    os_release: dict[str, str] | None = None,
    programs_on_path: tuple[str, ...] = (),
) -> None:
    """Make this test's computer look like another one.

    os_release=None means the /etc/os-release file is missing.
    """

    def fake_os_release() -> dict[str, str]:
        if os_release is None:
            raise OSError("no os-release file")
        return os_release

    def fake_which(program: str) -> str | None:
        return f"/usr/bin/{program}" if program in programs_on_path else None

    monkeypatch.setattr(platform, "system", lambda: system_name)
    monkeypatch.setattr(platform, "freedesktop_os_release", fake_os_release)
    monkeypatch.setattr(shutil, "which", fake_which)
    # Not root by default. raising=False lets this work on Windows, where geteuid doesn't exist.
    monkeypatch.setattr(os, "geteuid", lambda: 1000, raising=False)


def test_ubuntu_24_04_with_apt_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Linux", UBUNTU_24_04, programs_on_path=("apt-get",))
    assert find_system_info() == SystemInfo(
        os_name="linux", ubuntu_version="24.04", package_manager="apt", is_root=False
    )


def test_ubuntu_26_04_version_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Linux", UBUNTU_26_04, programs_on_path=("apt-get",))
    assert find_system_info().ubuntu_version == "26.04"


def test_debian_is_linux_with_apt_but_not_ubuntu(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Linux", DEBIAN_12, programs_on_path=("apt-get",))
    system = find_system_info()
    assert system.ubuntu_version is None
    assert system.package_manager == "apt"


def test_linux_mint_counts_as_not_ubuntu(monkeypatch: pytest.MonkeyPatch) -> None:
    # This is the known shortcut in find_ubuntu_version. The test shows it on purpose.
    pretend_to_be(monkeypatch, "Linux", LINUX_MINT_22, programs_on_path=("apt-get",))
    assert find_system_info().ubuntu_version is None


def test_missing_os_release_file_means_not_ubuntu(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Linux", os_release=None)
    assert find_system_info().ubuntu_version is None


def test_linux_without_apt_has_no_package_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Linux", UBUNTU_24_04, programs_on_path=())
    assert find_system_info().package_manager is None


def test_windows_with_winget_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Windows", programs_on_path=("winget",))
    assert find_system_info() == SystemInfo(
        os_name="windows", ubuntu_version=None, package_manager="winget", is_root=False
    )


def test_windows_without_winget_has_no_package_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Windows", programs_on_path=())
    assert find_system_info().package_manager is None


def test_macos_has_no_package_manager_in_this_version(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "Darwin", programs_on_path=("brew",))
    system = find_system_info()
    assert system.os_name == "macos"
    assert system.package_manager is None


def test_unknown_os_is_called_other(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_to_be(monkeypatch, "FreeBSD")
    assert find_system_info().os_name == "other"


def test_user_id_0_is_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    assert is_running_as_root() is True


def test_normal_user_is_not_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 1000, raising=False)
    assert is_running_as_root() is False


def test_windows_without_geteuid_is_not_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(os, "geteuid", raising=False)
    assert is_running_as_root() is False


@pytest.mark.parametrize(
    ("ubuntu_version", "expected"),
    [("24.04", True), ("25.04", True), ("26.04", True), ("22.04", False), (None, False)],
)
def test_supported_ubuntu_versions_come_from_tools_toml(
    ubuntu_version: str | None, expected: bool
) -> None:
    system = SystemInfo(
        os_name="linux", ubuntu_version=ubuntu_version, package_manager="apt", is_root=False
    )
    assert is_supported_ubuntu(system, load_tool_list()) is expected
