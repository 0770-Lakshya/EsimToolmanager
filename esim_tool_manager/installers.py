"""Installs or updates one tool with the package manager this computer has: apt, winget, or by hand.

make_install_plan() and make_update_plan() decide which commands to run, and
run_install_plan() runs them through commands.run_command(). cli.py checks first, asks
the user, and calls these only when needed. All tool facts come from tools.toml.
"""

import re
from dataclasses import dataclass

# Imported as a module so tests can replace commands.run_command with a fake.
from esim_tool_manager import commands
from esim_tool_manager.system_info import SystemInfo
from esim_tool_manager.tool_list import Tool

# A big KiCad install can take 20 minutes on slow internet. After 30 we stop waiting.
INSTALL_TIMEOUT_SECONDS = 30 * 60

# -y answers "yes" for the user. apt can't ask anyway, because run_command gives it no keyboard.
APT_INSTALL = ["apt-get", "install", "-y"]

# winget asks the user to accept the package's terms, and run_command gives it no keyboard.
# cli.py asks "Install ...?" before this runs, so the user has already said yes.
WINGET_INSTALL = [
    "winget", "install", "--exact", "--accept-source-agreements", "--accept-package-agreements",
]

# --only-upgrade makes apt upgrade packages that are already installed, and skip the rest.
# So we can list every package a tool might use (like ghdl-llvm and ghdl-gcc) and it's safe.
APT_UPGRADE = ["apt-get", "install", "--only-upgrade", "-y"]

# "env LC_ALL=C" makes apt-cache answer in English, so "Installed:" is always spelled the same.
APT_POLICY = ["env", "LC_ALL=C", "apt-cache", "policy"]

# The words used in messages for each action.
DONE_WORDS = {"install": "installed", "update": "updated"}


@dataclass(frozen=True)
class InstallPlan:
    """The commands that install (or update) one tool on this computer, in the order they run."""

    tool: Tool
    prepare_steps: list[list[str]]  # run first, like "apt-get update". If one fails, we stop.
    install_step: list[str] | None  # None means we can't do it here, so the user must
    backup_step: list[str] | None = None  # tried only if install_step fails (GHDL uses it)
    action: str = "install"  # "install" or "update", for the messages and the log


@dataclass(frozen=True)
class InstallResult:
    """How one install went, with one plain sentence for the user."""

    worked: bool
    message: str


def make_install_plan(tool: Tool, system: SystemInfo) -> InstallPlan:
    """Choose how to install this tool here: apt on Linux, winget on Windows, or by hand."""
    if system.package_manager == "apt":
        return make_apt_plan(tool, system)
    if system.package_manager == "winget" and tool.winget_id is not None:
        install_step = [*WINGET_INSTALL, "--id", tool.winget_id]
        return InstallPlan(tool, prepare_steps=[], install_step=install_step)
    return InstallPlan(tool, prepare_steps=[], install_step=None)


def make_apt_plan(tool: Tool, system: SystemInfo) -> InstallPlan:
    """Build the apt commands: refresh the package list, add a PPA if needed, then install."""
    # Without "apt-get update", a fresh Ubuntu has an empty or old package list,
    # and apt says "Unable to locate package" even for packages that exist.
    prepare_steps = [with_sudo(["apt-get", "update"], system)]
    rule = tool.ubuntu_rules.get(system.ubuntu_version) if system.ubuntu_version else None
    if rule is not None and rule.ppa is not None:
        # add-apt-repository comes from software-properties-common, which small
        # Ubuntu images (like Docker's) don't have. It also runs "apt-get update" by itself.
        prepare_steps.append(with_sudo([*APT_INSTALL, "software-properties-common"], system))
        prepare_steps.append(with_sudo(["add-apt-repository", "-y", f"ppa:{rule.ppa}"], system))
    install_step = with_sudo([*APT_INSTALL, *tool.apt_packages], system)
    backup_step = None
    if tool.apt_backup_packages:
        backup_step = with_sudo([*APT_INSTALL, *tool.apt_backup_packages], system)
    return InstallPlan(tool, prepare_steps, install_step, backup_step)


def make_update_plan(tool: Tool, system: SystemInfo) -> InstallPlan:
    """Choose how to update this tool here. Only apt can do it. Elsewhere the user must."""
    if system.package_manager != "apt":
        # shortcut: no "winget upgrade" yet, because winget says "no upgrade found" with an
        # error code and it isn't tested on a real Windows. Add it when someone can test it.
        return InstallPlan(tool, prepare_steps=[], install_step=None, action="update")
    packages = [*tool.apt_packages, *tool.apt_backup_packages]
    install_step = with_sudo([*APT_UPGRADE, *packages], system)
    # No "apt-get update" here: cli.py refreshes the list once, before checking any tool.
    return InstallPlan(tool, prepare_steps=[], install_step=install_step, action="update")


def find_apt_update(tool: Tool) -> str | None:
    """Return text like "iverilog 12.0-2 to 12.0-3" if apt has a newer version, otherwise None.

    It asks apt-cache about each of the tool's packages that is installed.
    """
    for package in [*tool.apt_packages, *tool.apt_backup_packages]:
        output = commands.run_command([*APT_POLICY, package]).output
        installed = read_policy_line(output, "Installed")
        newest = read_policy_line(output, "Candidate")
        # shortcut: "different" counts as "newer". apt's Candidate is the version apt would
        # install, so it is only older if someone pinned an old version on purpose.
        if installed not in (None, "(none)") and newest is not None and installed != newest:
            return f"{package} {installed} to {newest}"
    return None


def read_policy_line(output: str, label: str) -> str | None:
    """Pick one value out of apt-cache policy's output, like "Installed: 12.0-2" gives "12.0-2"."""
    match = re.search(rf"^\s*{label}: (\S+)", output, re.MULTILINE)
    return match.group(1) if match else None


def refresh_package_list(system: SystemInfo, dry_run: bool = False) -> bool:
    """Run "apt-get update" once, so apt knows the newest versions. Return True if it worked.

    On a computer without apt there is nothing to refresh, so it returns True.
    """
    if system.package_manager != "apt":
        return True
    command = with_sudo(["apt-get", "update"], system)
    if dry_run:
        print(f"Would run: {' '.join(command)}")
        return True
    return run_step(command)


def with_sudo(command: list[str], system: SystemInfo) -> list[str]:
    """Put "sudo" in front of the command, unless we already run as root."""
    # In a Docker container we are root, and sudo is often not even installed there.
    return command if system.is_root else ["sudo", *command]


def run_install_plan(plan: InstallPlan, dry_run: bool = False) -> InstallResult:
    """Run the plan's commands in order and say how it went.

    With dry_run=True it only prints the commands it would run, and changes nothing.
    """
    name = plan.tool.name
    download_page = plan.tool.download_page
    action = plan.action
    done = DONE_WORDS[action]
    if plan.install_step is None:
        message = f"{name} can't be {done} automatically here. Get it from {download_page}"
        return InstallResult(worked=False, message=message)
    if dry_run:
        print_dry_run(plan)
        return InstallResult(worked=True, message=f"Dry run: {name} was not {done}.")
    for step in plan.prepare_steps:
        if not run_step(step):
            message = (
                f"Could not get ready to {action} {name}, because '{' '.join(step)}' failed. "
                "Check your internet connection. "
                "If another install is running, wait for it to finish."
            )
            return InstallResult(worked=False, message=message)
    if run_step(plan.install_step):
        return InstallResult(worked=True, message=f"{name} is {done}.")
    if plan.backup_step is not None and run_step(plan.backup_step):
        return InstallResult(worked=True, message=f"{name} is {done} from the backup packages.")
    message = f"Could not {action} {name}. The messages above say why. Or see {download_page}"
    return InstallResult(worked=False, message=message)


def run_step(command: list[str]) -> bool:
    """Print one command, run it with its output shown live, and return True if it worked."""
    # flush=True prints this line now, before the program's own output. Without it, Python
    # may hold the line back when the output goes to a file or a CI log, and the order looks wrong.
    print(f"Running: {' '.join(command)}", flush=True)
    # show_output=True so apt and winget print their own progress bars and sizes.
    result = commands.run_command(command, timeout=INSTALL_TIMEOUT_SECONDS, show_output=True)
    if not result.worked and result.output:
        # Output is only filled when the program never started (missing, too slow).
        print(result.output)
    return result.worked


def print_dry_run(plan: InstallPlan) -> None:
    """Print every command the plan would run, without running any of them."""
    for step in [*plan.prepare_steps, plan.install_step]:
        print(f"Would run: {' '.join(step)}")
    if plan.backup_step is not None:
        print(f"Would run, if that fails: {' '.join(plan.backup_step)}")
