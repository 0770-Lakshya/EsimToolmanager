"""The one and only single place that runs outside programs, like `ngspice --version` or `apt-get install`.

version_check.py and installers.py call run_command() here, and never subprocess themselves.
So the safety rules (a list, never shell=True, a time limit, clear errors) are written
once, and tests can fake this one function instead of running real programs.
"""

import subprocess
from dataclasses import dataclass

# Most version commands answer in under a second. 30 seconds leaves room for a slow
# first start. Installs take minutes, so installers.py will pass a bigger number.
DEFAULT_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class CommandResult:
    """What happened when we ran one outside program."""

    worked: bool  # True only when the program ran and finished with exit code 0
    output: str  # everything it printed. Empty when show_output=True (it went to the screen).
    exit_code: int | None = None  # None when the program never ran (missing or too slow)


def run_command(
    command: list[str], timeout: float = DEFAULT_TIMEOUT_SECONDS, show_output: bool = False
) -> CommandResult:
    """Run one outside program and return what happened.

    show_output=True lets the program write straight to the user's screen, so long
    installs show their own live progress (apt and winget show MB and speed).
    Expected problems (program missing, too slow, can't start) come back as
    CommandResult(worked=False) with a clear message, never as a traceback.
    """
    check_command(command)
    program = command[0]
    try:
        finished = subprocess.run(
            command,  # a list, and no shell=True: text like "; rm -rf" stays plain text
            # None means "use our terminal", PIPE means "catch it for us to read".
            stdout=None if show_output else subprocess.PIPE,
            stderr=subprocess.STDOUT,  # some tools print their version to stderr
            stdin=subprocess.DEVNULL,  # never wait for typing; that would freeze our tool
            encoding="utf-8",
            errors="replace",  # strange bytes become "?" marks instead of a crash
            timeout=timeout,
            check=False,  # a non-zero exit code is an answer, not a crash
        )
    except FileNotFoundError:
        message = f"Cannot find the program '{program}'. It is not installed, or not on PATH."
        return CommandResult(worked=False, output=message)
    except subprocess.TimeoutExpired:
        message = f"'{program}' did not finish within {timeout} seconds, so it was stopped."
        return CommandResult(worked=False, output=message)
    except OSError as error:
        # For example: the file exists but we're not allowed to run it.
        message = f"Could not start '{program}': {error.strerror}"
        return CommandResult(worked=False, output=message)
    # finished.stdout is None when the output went to the screen, so we keep "" instead.
    return CommandResult(
        worked=finished.returncode == 0,
        output=finished.stdout or "",
        exit_code=finished.returncode,
    )


def check_command(command: list[str]) -> None:
    """Stop if the command is not a non-empty list of text, like ["ngspice", "--version"].

    This is a mistake in our own code, not the user's, so it raises instead of
    returning a result.
    """
    is_list_of_text = (
        isinstance(command, list)
        and command != []
        and all(isinstance(part, str) for part in command)
    )
    if not is_list_of_text:
        raise ValueError(
            f'A command must be a list of text, like ["ngspice", "--version"]: {command!r}'
        )
