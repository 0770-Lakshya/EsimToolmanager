# eSim Tool Manager

A small command line tool that checks, and installs, the outside programs eSim needs:
KiCad, Ngspice, GHDL, Verilator and Icarus Verilog.

This is my submission for Task 5 (Automated Tool Manager) of the FOSSEE eSim screening task.

## Why it exists

eSim 2.6 installs its tools with one long Bash script for each Ubuntu version. If one step
fails, the whole script stops, and there is no quick way to see which tools you have, which
versions they are, or to install just one of them.

This tool does those three things. It covers four of the task's six requirements:

- **Dependency checker (4):** finds each tool, reads its real version, and says if it is
  missing, too old, or set up wrong.
- **Installation (1):** installs one tool, or all of them, with the right package for your
  Ubuntu version.
- **Updates (2):** finds tools that have a newer version in apt, and upgrades them.
- **User interface (5):** a command line with a table of tools and versions, plus a log of
  every install and update.

## Quick start

You need Python 3.11 or newer. Ubuntu 24.04 and newer already have it. Nothing else is needed,
because the tool uses only Python's standard library.

```bash
git clone https://github.com/0770-Lakshya/EsimToolmanager.git
cd EsimToolmanager
python3 -m esim_tool_manager status
```

On Windows, type `python` instead of `python3`.

If you want a short `esim-tm` command instead, run `pip install .` in the folder once.

## Commands

| Command | What it does |
|---|---|
| `list` | Shows every tool eSim needs, and what each one is for. |
| `status` | Checks which tools are installed and new enough, and says what to do next. |
| `status --json` | The same check as JSON, for other programs to read. |
| `install` | Installs every tool that is missing or too old. It asks before each one. |
| `install ghdl kicad` | Installs only the tools you name. |
| `install --dry-run` | Shows the exact commands it would run, and changes nothing. |
| `install --yes` | Installs without asking. Useful in scripts. |
| `update` | Refreshes apt's list, then upgrades every installed tool that has a newer version. It asks before each one. |
| `update ghdl` | Updates only the tools you name. `--dry-run` and `--yes` work here too. |

Exit codes, so scripts can tell what happened without reading the text:

| Code | Meaning |
|---|---|
| 0 | Every tool is ready (or the dry run can install everything). |
| 1 | At least one tool is missing, too old, or has a problem. |
| 2 | Wrong command, or a tool name it doesn't know. |
| 3 | `tools.toml` has a mistake. |

## Example

A fresh Ubuntu 24.04 container, as a normal user:

```text
$ python3 -m esim_tool_manager install iverilog
System: Ubuntu 24.04 (package manager: apt)

Icarus Verilog:
  Not found on this computer.
  Install Icarus Verilog? [y/N] y
Running: sudo apt-get update
Running: sudo apt-get install -y iverilog
  ...apt prints its own progress here...
  Icarus Verilog is installed.
  Check after install: Version 12.0 works with eSim.

$ python3 -m esim_tool_manager status
System: Ubuntu 24.04 (package manager: apt)

  Tool            State     Found     Needed
  KiCad           MISSING   -         9 or newer
  Ngspice         MISSING   -         any
  GHDL            MISSING   -         any
  Verilator       MISSING   -         5.0 or newer
  Icarus Verilog  OK        12.0      any

What to do:
  KiCad: Not found on this computer.
    Download page: https://www.kicad.org/download/
  ...

1 of 5 tools are ready.
```

And an update. This container had an older GHDL on purpose:

```text
$ python3 -m esim_tool_manager update ghdl --yes
System: Ubuntu 24.04 (package manager: apt)
Running: apt-get update

GHDL:
  Newer version found: ghdl-llvm 4.1.0+dfsg-0ubuntu2 to 4.1.0+dfsg-0ubuntu2.1
Running: apt-get install --only-upgrade -y ghdl-llvm ghdl-gcc
  GHDL is updated.
  Check after update: Version 4.1.0 works with eSim.
```

## What it does on each system

| System | Check | Install |
|---|---|---|
| Ubuntu 24.04 | Yes | apt. KiCad comes from KiCad's official PPA, because Ubuntu's own KiCad 7 is too old. |
| Ubuntu 25.04, 26.04 | Yes | apt, from Ubuntu's own packages. |
| Other Linux with apt | Yes, with a warning | apt, using the general minimum versions. |
| Windows | Yes | winget for KiCad. The other tools get a download link. |
| macOS | Yes | No. eSim doesn't support macOS, so it only gives download links. |

Before installing, it always runs `apt-get update`, and it uses `sudo` only when you are not
already root.

## eSim-specific checks

These rules come from eSim 2.6's own install scripts (`install-eSim.sh` and `install-nghdl.sh`):

- **KiCad:** the minimum version depends on your Ubuntu: 9 on 24.04 and 26.04, 8 on 25.04.
- **GHDL:** installs `ghdl-llvm`, and `ghdl-gcc` if that fails. It never installs the plain
  `ghdl` package, because that can bring the `mcode` backend, which breaks eSim's NGHDL. If your
  GHDL already uses mcode, `status` reports it as a problem.
- **Verilator:** must be version 5 or newer.

## The action log

Every real install and update adds one line to `~/.esim/tool-manager/actions.log` (eSim keeps
its own settings in `~/.esim/`). Dry runs and skipped tools are not logged.

```text
2026-11-22 05:14:34  install  iverilog   worked  Icarus Verilog is installed.
2026-11-22 05:43:01  update   ghdl       worked  GHDL is updated.
```

## Adding a new tool

Every tool fact (names, version commands, minimum versions, packages, download links) lives in
one file, [esim_tool_manager/tools.toml](esim_tool_manager/tools.toml). The Python code reads
it and has no tool names in it.

To add a tool, copy an existing `[tools.<id>]` block and change the facts. When a new Ubuntu
version comes out, you add a block like `[tools.kicad.ubuntu."28.04"]`. No Python changes
are needed for either one.

## Running the tests

```bash
pip install pytest
pytest
```

The tests never install or run real programs. They replace the one function that runs outside
commands (`commands.run_command`) with a fake.

GitHub Actions runs the tests on Windows, Ubuntu and macOS with Python 3.11 and 3.14. It also
does a full real install of all five tools in fresh Ubuntu 24.04 and 26.04 containers, then
checks that `status` says they are all ready and that `update` finds nothing left to do.

## How the code is laid out

| File | Job |
|---|---|
| `tools.toml` | The list of tools and every fact about them. |
| `tool_list.py` | Reads `tools.toml` and checks it for mistakes. |
| `system_info.py` | Finds the OS, Ubuntu version, package manager, and whether you are root. |
| `commands.py` | The only place that runs outside programs. Never uses `shell=True`. |
| `version_check.py` | Runs a tool's version command, reads the version, and compares it. |
| `installers.py` | Builds the list of install or update commands for this computer, then runs it. |
| `logbook.py` | Writes the action log. |
| `cli.py` | The commands you type. It connects all the parts above. |

The design and the reasons behind it are in [docs/design.md](docs/design.md).

## Limitations

- The tool never uninstalls anything.
- `update` works only with apt. On Windows it gives the download page.
- On Windows, only KiCad installs automatically (through winget).
- It checks the normal `ngspice`. eSim 2.6 builds its own ngspice 45.2 inside NGHDL, and this
  tool doesn't check that one.
- Ubuntu-based systems like Linux Mint count as "not Ubuntu", so the general minimum versions
  are used there.
- If GHDL uses the mcode backend, the tool tells you, but you have to remove `ghdl-mcode` by hand.
- It doesn't set paths or environment variables (requirement 3).
- A full KiCad install is tested only in GitHub Actions. On my own machine I tested it as a
  dry run, because the download is large.

## License and credits

GPL-3.0, the same license as eSim.

The tool facts come from FOSSEE eSim 2.6 (`Ubuntu/install-eSim.sh` and
`nghdl/install-nghdl.sh`). The idea of testing real installs in fresh Ubuntu containers is
adapted from eSim's `test_platform_utils.yml`.
