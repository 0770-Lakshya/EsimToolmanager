"""Finds out what computer the tool manager is running on.

It answers four questions: which operating system, which Ubuntu version (if any),
which package manager can install tools, and whether we already run as root.
version_check.py, installers.py and cli.py use the SystemInfo object it returns.
"""

import os
import platform
import shutil
from dataclasses import dataclass

from esim_tool_manager.tool_list import ToolList

# platform.system() gives names like "Darwin". We turn them into short, plain ones.
OS_NAMES = {"Linux": "linux", "Windows": "windows", "Darwin": "macos"}

# For each OS: (the name we show, the program we look for on PATH).
# We look for "apt-get" and not "apt", because apt-get is the one made for scripts.
# There's no macOS entry: eSim doesn't support macOS, so there we only check tools.
PACKAGE_MANAGERS = {"linux": ("apt", "apt-get"), "windows": ("winget", "winget")}


@dataclass(frozen=True)
class SystemInfo:
    """What we know about this computer. It's found once, then passed to other parts."""

    os_name: str  # "linux", "windows", "macos", or "other"
    ubuntu_version: str | None  # like "24.04", or None when it's not Ubuntu
    package_manager: str | None  # "apt", "winget", or None when none is found
    is_root: bool  # True when sudo is not needed


def find_system_info() -> SystemInfo:
    """Look at this computer and return what we found as a SystemInfo."""
    os_name = find_os_name()
    return SystemInfo(
        os_name=os_name,
        ubuntu_version=find_ubuntu_version() if os_name == "linux" else None,
        package_manager=find_package_manager(os_name),
        is_root=is_running_as_root(),
    )


def find_os_name() -> str:
    """Return "linux", "windows" or "macos", or "other" for anything else."""
    return OS_NAMES.get(platform.system(), "other")


def find_ubuntu_version() -> str | None:
    """Return the Ubuntu version, like "24.04", or None when this Linux is not Ubuntu.

    It reads /etc/os-release, the standard file where Linux says what it is.
    """
    try:
        release_facts = platform.freedesktop_os_release()
    except OSError:
        # A few tiny Linux systems have no os-release file. We can't tell, so we say "not Ubuntu".
        return None
    # shortcut: Ubuntu-based systems like Linux Mint have their own ID and version number,
    # so they count as "not Ubuntu". Improve it if users of those systems ask.
    if release_facts.get("ID") != "ubuntu":
        return None
    return release_facts.get("VERSION_ID")


def find_package_manager(os_name: str) -> str | None:
    """Return "apt" or "winget" if this OS has it on PATH, otherwise None."""
    if os_name not in PACKAGE_MANAGERS:
        return None
    shown_name, program = PACKAGE_MANAGERS[os_name]
    # shutil.which searches PATH the same way a terminal does, and returns None if it's missing.
    return shown_name if shutil.which(program) else None


def is_running_as_root() -> bool:
    """Return True if we already have root rights, so installs don't need sudo."""
    # os.geteuid only exists on Linux and macOS. User id 0 is root.
    # shortcut: no admin check on Windows, because winget asks for admin rights
    # itself when it needs them. Add one if a Windows installer ever needs it.
    if not hasattr(os, "geteuid"):
        return False
    return os.geteuid() == 0


def is_supported_ubuntu(system: SystemInfo, tool_list: ToolList) -> bool:
    """Return True if this is an Ubuntu version that tools.toml says eSim supports."""
    # When ubuntu_version is None (not Ubuntu), "None in [...]" is simply False.
    return system.ubuntu_version in tool_list.supported_ubuntu_versions
