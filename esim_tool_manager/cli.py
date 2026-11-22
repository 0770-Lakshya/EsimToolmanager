"""The command line: what the user types, like `esim-tm status` or `esim-tm update ghdl`.

It reads the arguments, asks the other parts for answers (tool_list, system_info,
version_check, installers), prints them, and writes installs to the log (logbook).
It holds no tool facts and runs no outside commands itself.
"""

import argparse
import json
import sys
from dataclasses import asdict

from esim_tool_manager.installers import (
    InstallPlan,
    find_apt_update,
    make_install_plan,
    make_update_plan,
    refresh_package_list,
    run_install_plan,
)
from esim_tool_manager.logbook import write_action
from esim_tool_manager.system_info import SystemInfo, find_system_info, is_supported_ubuntu
from esim_tool_manager.tool_list import Tool, ToolList, ToolListError, load_tool_list
from esim_tool_manager.version_check import ToolCheck, ToolState, check_tool

PROGRAM_NAME = "esim-tm"

# Exit codes tell scripts (and GitHub Actions) what happened, without reading the text.
EXIT_OK = 0  # the command worked, and every tool is ready
EXIT_NEEDS_ATTENTION = 1  # at least one tool is missing, too old, or has a problem
EXIT_WRONG_COMMAND = 2  # the same code argparse uses when the user types a wrong command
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
    system = find_system_info()
    if chosen.command == "install":
        return install_tools(tool_list, system, chosen.tools, chosen.dry_run, chosen.yes)
    if chosen.command == "update":
        return update_tools(tool_list, system, chosen.tools, chosen.dry_run, chosen.yes)
    return show_status(tool_list, system, as_json=chosen.json)


def make_parser() -> argparse.ArgumentParser:
    """Describe the commands, so argparse can read them and write the --help text."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="Checks and installs the outside tools that eSim needs.",
        epilog="Exit codes: 0 = all tools ready, 1 = a tool needs attention, "
        "2 = wrong command or unknown tool, 3 = tools.toml has a mistake.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True, metavar="command")
    subcommands.add_parser("list", help="show every tool eSim needs, and what it does")
    status = subcommands.add_parser("status", help="check which tools are installed and new enough")
    status.add_argument("--json", action="store_true", help="print the result as JSON")
    install = subcommands.add_parser("install", help="install tools that are missing or too old")
    add_tool_arguments(install)
    update = subcommands.add_parser("update", help="upgrade installed tools to the newest version")
    add_tool_arguments(update)
    return parser


def add_tool_arguments(command_parser: argparse.ArgumentParser) -> None:
    """Add the arguments that install and update share: tool ids, --dry-run and --yes."""
    command_parser.add_argument(
        "tools", nargs="*", metavar="tool", help="tool ids, like ghdl or kicad (default: all tools)"
    )
    command_parser.add_argument(
        "--dry-run", action="store_true", help="show the commands, change nothing"
    )
    command_parser.add_argument("--yes", action="store_true", help="don't ask before each change")


def show_list(tool_list: ToolList) -> int:
    """Print every tool from tools.toml with its job, then the groups."""
    print(f"Tools that eSim {tool_list.esim_version} needs:\n")
    for tool in tool_list.tools.values():
        print(f"  {tool.tool_id:<11}{tool.name:<16}{tool.job}")
    print("\nGroups (eSim calls them modes):")
    for group_name, tool_ids in tool_list.groups.items():
        print(f"  {group_name + ':':<9}{', '.join(tool_ids)}")
    return EXIT_OK


def show_status(tool_list: ToolList, system: SystemInfo, as_json: bool = False) -> int:
    """Check every tool, print a table and what to do next, and return the exit code."""
    checks = [check_tool(tool, system) for tool in tool_list.tools.values()]
    ready_count = sum(1 for check in checks if check.state == ToolState.OK)
    exit_code = EXIT_OK if ready_count == len(checks) else EXIT_NEEDS_ATTENTION
    if as_json:
        print(checks_as_json(checks, system))
        return exit_code
    for line in describe_system(system, tool_list):
        print(line)
    print_status_table(checks, system)
    print_next_steps(checks)
    print(f"\n{ready_count} of {len(checks)} tools are ready.")
    return exit_code


def checks_as_json(checks: list[ToolCheck], system: SystemInfo) -> str:
    """Turn the checks into JSON text, so another program (like eSim's window) can read them."""
    tools = [
        {
            "id": check.tool.tool_id,
            "name": check.tool.name,
            "state": check.state,  # a StrEnum, so it becomes plain text like "too_old"
            "found_version": check.found_version,
            "needed_version": check.tool.minimum_version_for(system.ubuntu_version),
            "found_at": check.found_at,
            "message": check.message,
        }
        for check in checks
    ]
    return json.dumps({"system": asdict(system), "tools": tools}, indent=2)


def install_tools(
    tool_list: ToolList, system: SystemInfo, tool_ids: list[str], dry_run: bool, assume_yes: bool
) -> int:
    """Install each chosen tool that isn't ready yet. No tool ids means every tool."""
    chosen_tools = choose_tools(tool_list, tool_ids)
    if chosen_tools is None:
        return EXIT_WRONG_COMMAND
    for line in describe_system(system, tool_list):
        print(line)
    all_ready = [install_one(tool, system, dry_run, assume_yes) for tool in chosen_tools]
    return EXIT_OK if all(all_ready) else EXIT_NEEDS_ATTENTION


def update_tools(
    tool_list: ToolList, system: SystemInfo, tool_ids: list[str], dry_run: bool, assume_yes: bool
) -> int:
    """Upgrade each chosen tool that apt has a newer version of. No tool ids means every tool."""
    chosen_tools = choose_tools(tool_list, tool_ids)
    if chosen_tools is None:
        return EXIT_WRONG_COMMAND
    for line in describe_system(system, tool_list):
        print(line)
    # Refresh once at the start, so apt knows the newest versions before we compare.
    if not refresh_package_list(system, dry_run):
        message = "Error: could not refresh apt's package list. Check your internet connection."
        print(message, file=sys.stderr)
        return EXIT_NEEDS_ATTENTION
    all_ready = [update_one(tool, system, dry_run, assume_yes) for tool in chosen_tools]
    return EXIT_OK if all(all_ready) else EXIT_NEEDS_ATTENTION


def choose_tools(tool_list: ToolList, tool_ids: list[str]) -> list[Tool] | None:
    """Turn the tool ids the user typed into Tools. If one is unknown, print an error and return None."""
    unknown_ids = [tool_id for tool_id in tool_ids if tool_id not in tool_list.tools]
    if unknown_ids:
        known_ids = ", ".join(tool_list.tools)
        print(f"Error: unknown tool {', '.join(unknown_ids)}. Known: {known_ids}", file=sys.stderr)
        return None
    if not tool_ids:
        return list(tool_list.tools.values())
    return [tool_list.tools[tool_id] for tool_id in tool_ids]


def install_one(tool: Tool, system: SystemInfo, dry_run: bool, assume_yes: bool) -> bool:
    """Install one tool if it isn't ready, and return True if it is ready afterwards."""
    print(f"\n{tool.name}:")
    check = check_tool(tool, system)
    if check.state == ToolState.OK:
        print(f"  Already ready. {check.message}")
        return True
    print(f"  {check.message}")
    return carry_out(make_install_plan(tool, system), system, dry_run, assume_yes)


def update_one(tool: Tool, system: SystemInfo, dry_run: bool, assume_yes: bool) -> bool:
    """Upgrade one installed tool if apt has a newer one. Return True if it is ready afterwards."""
    print(f"\n{tool.name}:")
    check = check_tool(tool, system)
    if check.state == ToolState.MISSING:
        print(f"  Not installed. To install it, run: {PROGRAM_NAME} install {tool.tool_id}")
        return False
    plan = make_update_plan(tool, system)
    if plan.install_step is not None:
        newer = find_apt_update(tool)
        if newer is None:
            print(f"  No newer version in apt. {check.message}")
            return check.state == ToolState.OK
        print(f"  Newer version found: {newer}")
    return carry_out(plan, system, dry_run, assume_yes)


def carry_out(plan: InstallPlan, system: SystemInfo, dry_run: bool, assume_yes: bool) -> bool:
    """Ask the user, run the plan, log it, and check the tool again.

    Return True if the tool is ready afterwards. A dry run returns True if the plan could run.
    """
    tool = plan.tool
    can_run = plan.install_step is not None
    question = f"{plan.action.capitalize()} {tool.name}?"
    if can_run and not dry_run and not assume_yes and not ask_yes_no(question):
        print("  Skipped.")
        return False
    result = run_install_plan(plan, dry_run)
    print(f"  {result.message}")
    if dry_run or not can_run:
        return result.worked
    write_action(plan.action, tool.tool_id, result.worked, result.message)
    if not result.worked:
        return False
    # The package manager said yes, but we check again: the version could still be too old.
    check_after = check_tool(tool, system)
    print(f"  Check after {plan.action}: {check_after.message}")
    return check_after.state == ToolState.OK


def ask_yes_no(question: str) -> bool:
    """Ask the user a question. Only "y" or "yes" means yes."""
    try:
        answer = input(f"  {question} [y/N] ")
    except EOFError:
        # No keyboard to answer with (for example, inside a script), so we take it as no.
        print()  # end the question's line, which never got an Enter
        return False
    return answer.strip().lower() in ("y", "yes")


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
