"""Finds which version of each tool is installed, and whether eSim can use it.

For one tool it finds the program, runs its version command through
commands.run_command(), reads the version number with the tool's regex, and compares
it with the minimum from tools.toml. cli.py shows the results, and installers.py
will use them to decide what to install.
"""

import os
import re
import shutil
from dataclasses import dataclass
from enum import StrEnum

# We import the module, not the function, and call commands.run_command(...).
# That way a test can swap commands.run_command for a fake, and this file uses the fake.
from esim_tool_manager import commands
from esim_tool_manager.system_info import SystemInfo
from esim_tool_manager.tool_list import VERSION_TEXT, Tool


class ToolState(StrEnum):
    """The four answers a check can give. Each value is plain text, so --json can print it."""

    OK = "ok"  # found, and new enough
    MISSING = "missing"  # not found on this computer
    TOO_OLD = "too_old"  # found, but older than eSim needs
    PROBLEM = "problem"  # found, but it didn't answer, or it's set up wrong


@dataclass(frozen=True)
class ToolCheck:
    """The result of checking one tool."""

    tool: Tool
    state: ToolState
    message: str  # one plain sentence for the user
    found_at: str | None = None  # the program's full path, when found
    found_version: str | None = None
    needed_version: str | None = None  # None means any version is fine


def check_tool(tool: Tool, system: SystemInfo) -> ToolCheck:
    """Find one tool, read its version, and say whether eSim can use it."""
    command = version_command_for(tool, system)
    program_path = find_program(command[0], tool, system)
    if program_path is None:
        return ToolCheck(tool=tool, state=ToolState.MISSING, message="Not found on this computer.")
    # Run the exact program we found, so the version we show belongs to found_at.
    result = commands.run_command([program_path, *command[1:]])
    if result.exit_code is None:
        # It was too slow, or could not start. result.output already says which one.
        return ToolCheck(tool, ToolState.PROBLEM, result.output, found_at=program_path)
    # We don't stop on a non-zero exit code. Some tools print their version and then
    # exit with an error (for example, because we gave them no input files).
    # The version is all we need.
    known_problem = find_known_problem(tool, result.output)
    if known_problem is not None:
        return ToolCheck(tool, ToolState.PROBLEM, known_problem, found_at=program_path)
    found_version = read_version(result.output, tool.version_pattern)
    if found_version is None:
        message = f"Found, but could not read a version from: {first_line(result.output)}"
        return ToolCheck(tool, ToolState.PROBLEM, message, found_at=program_path)
    return judge_version(tool, system, program_path, found_version)


def version_command_for(tool: Tool, system: SystemInfo) -> list[str]:
    """Return the command that prints this tool's version on this OS."""
    if system.os_name == "windows" and tool.version_command_windows:
        return tool.version_command_windows
    return tool.version_command


def find_program(program: str, tool: Tool, system: SystemInfo) -> str | None:
    """Return the program's full path, or None if it can't be found.

    It looks on PATH first, like a terminal does. On Windows it then looks in the
    tool's windows_folders, because some installers (like KiCad's) don't add to PATH.
    """
    found_on_path = shutil.which(program)
    if found_on_path is not None:
        return found_on_path
    if system.os_name != "windows" or not tool.windows_folders:
        return None
    # which() can search our own list of folders too. On Windows it adds ".exe" by itself.
    return shutil.which(program, path=os.pathsep.join(tool.windows_folders))


def find_known_problem(tool: Tool, output: str) -> str | None:
    """Return the message of the first known problem whose text is in the output, if any."""
    for problem in tool.known_problems:
        if problem.if_output_contains in output:
            return problem.message
    return None


def read_version(output: str, version_pattern: str) -> str | None:
    """Pick the version out of a tool's output with its regex, or return None."""
    match = re.search(version_pattern, output)
    if match is None:
        return None
    version = match.group(1)
    # A loose regex could catch text like "abc". Only numbers and dots can be compared.
    return version if VERSION_TEXT.fullmatch(version) else None


def judge_version(
    tool: Tool, system: SystemInfo, program_path: str, found_version: str) -> ToolCheck:
    """Compare the found version with the minimum for this computer, and say OK or too old."""
    needed_version = tool.minimum_version_for(system.ubuntu_version)
    if is_new_enough(found_version, needed_version):
        state = ToolState.OK
        message = f"Version {found_version} works with eSim."
    else:
        state = ToolState.TOO_OLD
        message = f"Version {found_version} is too old. eSim needs {needed_version} or newer."
    return ToolCheck(tool, state, message, program_path, found_version, needed_version)


def is_new_enough(found_version: str, needed_version: str | None) -> bool:
    """Return True if found_version is the same as or newer than needed_version.

    Versions are compared as numbers, part by part, so "10.0" is newer than "9".
    Compared as text, "10.0" would come before "9", just like "a" comes before "b".
    """
    if needed_version is None:
        return True
    found_numbers = version_numbers(found_version)
    needed_numbers = version_numbers(needed_version)
    # Fill the shorter one with zeros, so "45" and "45.0" count as the same version.
    size = max(len(found_numbers), len(needed_numbers))
    found_numbers += (0,) * (size - len(found_numbers))
    needed_numbers += (0,) * (size - len(needed_numbers))
    return found_numbers >= needed_numbers


def version_numbers(version: str) -> tuple[int, ...]:
    """Turn "5.020" into (5, 20), so Python can compare versions part by part."""
    return tuple(int(part) for part in version.split("."))


def first_line(output: str) -> str:
    """Return the first non-empty line of the output, to keep messages short."""
    for line in output.splitlines():
        if line.strip():
            return line.strip()
    return "(no output)"
