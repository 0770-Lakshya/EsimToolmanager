"""Reads tools.toml, the one list of outside tools that eSim needs.

It checks the file for mistakes and turns it into simple Python objects
(Tool and ToolList). Other files use these objects and never read the TOML themselves.
"""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# tools.toml sits next to this file. Building the path from __file__ means
# the file is found no matter which folder the program is started from.
TOOLS_FILE = Path(__file__).parent / "tools.toml"

# The keys each part of tools.toml must have, or may have.
TOP_LEVEL_KEYS = ("esim_version", "supported_ubuntu_versions", "groups", "tools")
REQUIRED_TOOL_KEYS = (
    "name", "job", "version_command", "version_pattern", "apt_packages", "download_page",
)
OPTIONAL_TOOL_KEYS = (
    "version_command_windows", "minimum_version", "apt_backup_packages", "winget_id",
    "windows_folders", "note", "ubuntu", "known_problems",
)
UBUNTU_RULE_KEYS = ("minimum_version", "ppa")
KNOWN_PROBLEM_KEYS = ("if_output_contains", "message")

# These keys hold commands or package names, so they must be lists like ["ngspice", "--version"].
# Commands are always run as lists, never as one string through a shell.
LIST_KEYS = (
    "version_command", "version_command_windows", "apt_packages", "apt_backup_packages",
    "windows_folders",
)

# A version we compare against: numbers joined by dots, like "9" or "5.0".
VERSION_TEXT = re.compile(r"\d+(\.\d+)*")


class ToolListError(Exception):
    """Raised when tools.toml is missing or has a mistake. The message says what to fix."""


# frozen=True means an object cannot be changed after it is made.
# The facts come from the file, so nothing should change them while the program runs.
@dataclass(frozen=True)
class KnownProblem:
    """Text in a tool's version output that means "found, but set up wrong"."""

    if_output_contains: str
    message: str


@dataclass(frozen=True)
class UbuntuRule:
    """Rules for one Ubuntu version only: a different minimum version, or a PPA to add first."""

    minimum_version: str | None = None
    ppa: str | None = None


@dataclass(frozen=True)
class Tool:
    """Everything tools.toml says about one tool."""

    tool_id: str
    name: str
    job: str
    version_command: list[str]
    version_pattern: str
    apt_packages: list[str]
    download_page: str
    version_command_windows: list[str] | None = None
    minimum_version: str | None = None
    apt_backup_packages: list[str] = field(default_factory=list)
    winget_id: str | None = None
    windows_folders: list[str] = field(default_factory=list)
    note: str | None = None
    ubuntu_rules: dict[str, UbuntuRule] = field(default_factory=dict)
    known_problems: list[KnownProblem] = field(default_factory=list)

    def minimum_version_for(self, ubuntu_version: str | None) -> str | None:
        """Return the oldest version eSim accepts here, or None if any version is fine.

        A rule for this Ubuntu version wins over the general minimum.
        Pass None when the computer is not running Ubuntu.
        """
        rule = self.ubuntu_rules.get(ubuntu_version) if ubuntu_version else None
        if rule is not None and rule.minimum_version is not None:
            return rule.minimum_version
        return self.minimum_version


@dataclass(frozen=True)
class ToolList:
    """All tools from tools.toml, their groups, and the eSim and Ubuntu versions they are for."""

    esim_version: str
    supported_ubuntu_versions: list[str]
    tools: dict[str, Tool]
    groups: dict[str, list[str]]

    def tools_in_group(self, group_name: str) -> list[Tool]:
        """Return the tools in one group, like "analog" or "digital", in the file's order."""
        if group_name not in self.groups:
            known_groups = ", ".join(self.groups)
            raise ToolListError(f"There is no group '{group_name}'. Known groups: {known_groups}")
        return [self.tools[tool_id] for tool_id in self.groups[group_name]]


def load_tool_list(path: Path = TOOLS_FILE) -> ToolList:
    """Read tools.toml, check it for mistakes, and return it as a ToolList.

    Raises ToolListError with a clear message if anything is missing or wrong.
    """
    raw_data = read_toml_file(path)
    check_keys(str(path), raw_data, required=TOP_LEVEL_KEYS, optional=())
    tools = {tool_id: make_tool(tool_id, facts) for tool_id, facts in raw_data["tools"].items()}
    check_groups(raw_data["groups"], tools)
    return ToolList(
        esim_version=raw_data["esim_version"],
        supported_ubuntu_versions=raw_data["supported_ubuntu_versions"],
        tools=tools,
        groups=raw_data["groups"],
    )


def read_toml_file(path: Path) -> dict:
    """Open a TOML file and return what is inside as a dictionary."""
    try:
        # tomllib needs binary mode ("rb"). It then reads the file as UTF-8 itself,
        # so Windows' own default text encoding cannot break it.
        with path.open("rb") as file:
            return tomllib.load(file)
    # "from None" hides Python's long error chain, so the user sees one clear message.
    except FileNotFoundError:
        raise ToolListError(f"Cannot find the tool list: {path}") from None
    except tomllib.TOMLDecodeError as error:
        raise ToolListError(f"{path} has a TOML mistake: {error}") from None


def make_tool(tool_id: str, facts: dict) -> Tool:
    """Check one [tools.<id>] block and turn it into a Tool."""
    place = f"[tools.{tool_id}]"
    check_keys(place, facts, required=REQUIRED_TOOL_KEYS, optional=OPTIONAL_TOOL_KEYS)
    check_list_keys(place, facts)
    check_version_pattern(place, facts["version_pattern"])
    check_minimum_version(place, facts.get("minimum_version"))
    return Tool(
        tool_id=tool_id,
        name=facts["name"],
        job=facts["job"],
        version_command=facts["version_command"],
        version_pattern=facts["version_pattern"],
        apt_packages=facts["apt_packages"],
        download_page=facts["download_page"],
        version_command_windows=facts.get("version_command_windows"),
        minimum_version=facts.get("minimum_version"),
        apt_backup_packages=facts.get("apt_backup_packages", []),
        winget_id=facts.get("winget_id"),
        windows_folders=facts.get("windows_folders", []),
        note=facts.get("note"),
        ubuntu_rules=make_ubuntu_rules(tool_id, facts.get("ubuntu", {})),
        known_problems=make_known_problems(tool_id, facts.get("known_problems", [])),
    )


def make_ubuntu_rules(tool_id: str, raw_rules: dict) -> dict[str, UbuntuRule]:
    """Turn the [tools.<id>.ubuntu."<version>"] blocks into UbuntuRules, keyed by Ubuntu version."""
    rules = {}
    for ubuntu_version, facts in raw_rules.items():
        place = f'[tools.{tool_id}.ubuntu."{ubuntu_version}"]'
        check_keys(place, facts, required=(), optional=UBUNTU_RULE_KEYS)
        check_minimum_version(place, facts.get("minimum_version"))
        rules[ubuntu_version] = UbuntuRule(
            minimum_version=facts.get("minimum_version"), ppa=facts.get("ppa")
        )
    return rules


def make_known_problems(tool_id: str, raw_problems: list) -> list[KnownProblem]:
    """Turn the [[tools.<id>.known_problems]] blocks into KnownProblem objects."""
    problems = []
    for facts in raw_problems:
        place = f"[[tools.{tool_id}.known_problems]]"
        check_keys(place, facts, required=KNOWN_PROBLEM_KEYS, optional=())
        problems.append(
            KnownProblem(if_output_contains=facts["if_output_contains"], message=facts["message"])
        )
    return problems


def check_keys(
    place: str, facts: dict, required: tuple[str, ...], optional: tuple[str, ...]
) -> None:
    """Stop with a clear message if a block misses a required key or has an unknown one.

    Unknown keys are caught on purpose: a typo like "minimum_verison" would
    otherwise be skipped silently, and every version would pass.
    """
    missing_keys = [key for key in required if key not in facts]
    if missing_keys:
        raise ToolListError(f"{place} is missing: {', '.join(missing_keys)}")
    unknown_keys = [key for key in facts if key not in required + optional]
    if unknown_keys:
        raise ToolListError(
            f"{place} has unknown keys (spelling mistake?): {', '.join(unknown_keys)}"
        )


def check_list_keys(place: str, facts: dict) -> None:
    """Stop if a command or package key is not a list of text, like ["ngspice", "--version"]."""
    for key in LIST_KEYS:
        if key not in facts:
            continue
        value = facts[key]
        is_list_of_text = (
            isinstance(value, list) and value != [] and all(isinstance(item, str) for item in value)
        )
        if not is_list_of_text:
            raise ToolListError(
                f'{place} "{key}" must be a list of text, like ["ngspice", "--version"]'
            )


def check_version_pattern(place: str, pattern: str) -> None:
    """Stop if version_pattern is not a working regex with exactly one ( ) group.

    That one group is the part that holds the version number.
    """
    try:
        compiled_pattern = re.compile(pattern)
    except re.error as error:
        raise ToolListError(f"{place} version_pattern is not a valid regex: {error}") from None
    if compiled_pattern.groups != 1:
        raise ToolListError(
            f"{place} version_pattern needs exactly one ( ) group around the version, "
            f"but has {compiled_pattern.groups}. Write other groups as (?: )."
        )


def check_minimum_version(place: str, minimum_version: object) -> None:
    """Stop if a minimum_version is not numbers and dots in quotes, like "9" or "5.0".

    Without quotes, TOML reads 5.10 as a decimal number and quietly turns it into 5.1.
    """
    if minimum_version is None:
        return
    if not isinstance(minimum_version, str) or not VERSION_TEXT.fullmatch(minimum_version):
        raise ToolListError(
            f'{place} minimum_version must be numbers and dots in quotes, like "5.0" '
            f"(found {minimum_version!r})"
        )


def check_groups(groups: dict[str, list[str]], tools: dict[str, Tool]) -> None:
    """Stop if a group names a tool that has no [tools.<id>] block."""
    for group_name, tool_ids in groups.items():
        unknown_tools = [tool_id for tool_id in tool_ids if tool_id not in tools]
        if unknown_tools:
            raise ToolListError(
                f"Group '{group_name}' names unknown tools: {', '.join(unknown_tools)}"
            )
