"""Keeps a log of what the tool manager did, in ~/.esim/tool-manager/actions.log.

cli.py calls write_action() after each install, so a user (or a mentor) can see
later what was installed, when, and whether it worked. The file is plain text, one line per action.
"""

import sys
from datetime import datetime
from pathlib import Path

# eSim keeps its own settings in ~/.esim/, so ours go in a folder of their own inside it.
LOG_FOLDER = Path.home() / ".esim" / "tool-manager"
LOG_FILE = LOG_FOLDER / "actions.log"


def write_action(
    action: str, tool_id: str, worked: bool, message: str, log_file: Path = LOG_FILE
) -> None:
    """Add one line to the end of the log, with the time, the action, and how it went.

    If the log can't be written, it prints a warning and goes on. The install already
    happened, so a log problem must not turn it into a crash.
    """
    time_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    outcome = "worked" if worked else "failed"
    line = f"{time_now}  {action:<8} {tool_id:<10} {outcome:<7} {message}\n"
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        # "a" adds to the end, so old lines are kept. UTF-8 so Windows can't break the text.
        with log_file.open("a", encoding="utf-8") as file:
            file.write(line)
    except OSError as error:
        print(f"Warning: could not write the log {log_file}: {error.strerror}", file=sys.stderr)
