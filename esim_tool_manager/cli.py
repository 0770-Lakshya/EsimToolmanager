"""The command line: what the user types, like `esim-tm status` or `esim-tm list`.

It reads the arguments, asks the other parts for answers (tool_list, system_info,
version_check), and prints them as plain text. It holds no tool facts and runs no
outside commands itself.
"""

import argparse
import sys

from esim_tool_manager.system_info import SystemInfo, find_system_info, is_supported_ubuntu
from esim_tool_manager.tool_list import ToolList, ToolListError, load_tool_list
from esim_tool_manager.version_check import ToolCheck, ToolState, check_tool

PROGRAM_NAME = "esim-tm"

# Exit codes tell scripts (and GitHub Actions) what happened, without reading the text.
EXIT_OK = 0  # the command worked, and every tool is ready
EXIT_NEEDS_ATTENTION = 1  # at least one tool is missing, too old, or has a problem
# 2 is taken: argparse uses it when the user types a wrong command.
EXIT_TOOL_LIST_BROKEN = 3

# How each SystemInfo.os_name is shown to the user.
OS_TITLES = {"linux": "Linux", "windows": "Windows", "macos": "macOS", "other": "Unknown system"}


def main(arguments: list[str] | None = None) -> int:
    """Run the command the user typed, print the answer, and return the exit code.

    arguments=None means "read what was typed in the terminal". Tests pass their own list.
    """
    chosen = make_parser().parse_args(arguments)
    try:
        tool_list = load_tool_list()
    except ToolListError as error:
        # The message already says what is wrong in tools.toml, so we show only that.
        print(f"Error: {error}", file=sys.stderr)
        return EXIT_TOOL_LIST_BROKEN
    if chosen.command == "list":
        return show_list(tool_list)
    return show_status(tool_list, find_system_info())


def make_parser() -> argparse.ArgumentParser:
    """Describe the commands, so argparse can read them and write the --help text."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="Checks the outside tools that eSim needs, and their versions.",
        epilog="Exit codes: 0 = all tools ready, 1 = a tool needs attention, "
        "2 = wrong command, 3 = tools.toml has a mistake.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True, metavar="command")
    subcommands.add_parser("list", help="show every tool eSim needs, and what it does")
    subcommands.add_parser("status", help="check which tools are installed and new enough")
    return parser


def show_list(tool_list: ToolList) -> int:
    """Print every tool from tools.toml with its job, then the groups."""
    print(f"Tools that eSim {tool_list.esim_version} needs:\n")
    for tool in tool_list.tools.values():
        print(f"  {tool.tool_id:<11}{tool.name:<16}{tool.job}")
    print("\nGroups (eSim calls them modes):")
    for group_name, tool_ids in tool_list.groups.items():
        print(f"  {group_name + ':':<9}{', '.join(tool_ids)}")
    return EXIT_OK


def show_status(tool_list: ToolList, system: SystemInfo) -> int:
    """Check every tool, print a table and what to do next, and return the exit code."""
    for line in describe_system(system, tool_list):
        print(line)
    checks = [check_tool(tool, system) for tool in tool_list.tools.values()]
    print_status_table(checks, system)
    print_next_steps(checks)
    ready_count = sum(1 for check in checks if check.state == ToolState.OK)
    print(f"\n{ready_count} of {len(checks)} tools are ready.")
    return EXIT_OK if ready_count == len(checks) else EXIT_NEEDS_ATTENTION


def describe_system(system: SystemInfo, tool_list: ToolList) -> list[str]:
    """Return a line that says what this computer is, plus a warning if eSim doesn't support it."""
    if system.ubuntu_version is not None:
        system_name = f"Ubuntu {system.ubuntu_version}"
    else:
        system_name = OS_TITLES[system.os_name]
    package_manager = system.package_manager or "none found"
    lines = [f"System: {system_name} (package manager: {package_manager})"]
    supported = ", ".join(tool_list.supported_ubuntu_versions)
    if system.os_name == "linux" and not is_supported_ubuntu(system, tool_list):
        lines.append(
            f"Warning: on Linux, eSim {tool_list.esim_version} supports only Ubuntu {supported}. "
            "The general minimum versions are used below."
        )
    elif system.os_name in ("macos", "other"):
        lines.append(
            f"Warning: eSim {tool_list.esim_version} does not support this system. "
            "Tools can be checked, but not installed."
        )
    return lines


def print_status_table(checks: list[ToolCheck], system: SystemInfo) -> None:
    """Print one line per tool: its name, state, the version found, and the version needed."""
    print(f"\n  {'Tool':<16}{'State':<10}{'Found':<10}Needed")
    for check in checks:
        # Asked from tools.toml, so the Needed column is filled even when a tool is missing.
        needed_version = check.tool.minimum_version_for(system.ubuntu_version)
        needed = f"{needed_version} or newer" if needed_version else "any"
        state = check.state.replace("_", " ").upper()
        found = check.found_version or "-"
        print(f"  {check.tool.name:<16}{state:<10}{found:<10}{needed}")


def print_next_steps(checks: list[ToolCheck]) -> None:
    """For each tool that isn't ready, print what's wrong and where to get it."""
    not_ready = [check for check in checks if check.state != ToolState.OK]
    if not not_ready:
        return
    print("\nWhat to do:")
    for check in not_ready:
        print(f"  {check.tool.name}: {check.message}")
        print(f"    Download page: {check.tool.download_page}")
