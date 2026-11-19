"""Lets you run the tool with `python -m esim_tool_manager`, without installing it first."""

import sys

from esim_tool_manager.cli import main

# The guard stops the tool from running if another file only imports this one.
if __name__ == "__main__":
    # main() returns the exit code. sys.exit hands it to the terminal (0 = all good).
    sys.exit(main())
