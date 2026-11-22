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

If you want a short `esim-tm` command instead, install it into a virtual environment once.
(Ubuntu 24.04 and newer don't allow `pip install` outside one.)

```bash
sudo apt-get install -y python3-venv
python3 -m venv .venv
source .venv/bin/activate
pip install .
esim-tm status
```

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

These are real runs in fresh Ubuntu Docker containers. The only change: apt prints dozens of
its own progress lines, and those are folded into one grey `[apt output: N lines]` line.

**1. A fresh Ubuntu 26.04. Nothing is installed yet:**

![status on a fresh Ubuntu 26.04: all five tools missing](docs/images/status_fresh.svg)

**2. Installing one tool. It asks first, and checks the version after:**

![install iverilog: refresh apt, install, check the version again](docs/images/install_iverilog.svg)

**3. After installing four tools.** (KiCad was left out because it's a large download.)

![status after installing: four tools OK](docs/images/status_after_install.svg)

**4. Updating. This Ubuntu 24.04 had an older GHDL on purpose:**

![update ghdl: newer version found, upgraded, checked again](docs/images/update_ghdl.svg)

## Try it yourself (for reviewers)

Everything below runs inside a throwaway Docker container, so nothing on your computer
changes. Start from the folder where you cloned this repository.

**Check, install, and check again (Ubuntu 26.04):**

```bash
docker run --rm -it -v "$PWD:/app" -w /app ubuntu:26.04 bash
apt-get update && apt-get install -y python3
python3 -m esim_tool_manager status
python3 -m esim_tool_manager install iverilog ghdl
python3 -m esim_tool_manager status
cat ~/.esim/tool-manager/actions.log
```

Answer `n` once to see that nothing happens without your yes.

**See the KiCad PPA step, and a real update (Ubuntu 24.04):**

Ubuntu 24.04 has two versions of GHDL, so you can install the older one and let the tool
update it.

```bash
docker run --rm -it -v "$PWD:/app" -w /app ubuntu:24.04 bash
apt-get update && apt-get install -y python3
python3 -m esim_tool_manager install --dry-run
apt-get install -y ghdl-llvm=4.1.0+dfsg-0ubuntu2 ghdl-common=4.1.0+dfsg-0ubuntu2
python3 -m esim_tool_manager update ghdl
```

**Run the tests inside the container:**

```bash
apt-get install -y python3-pytest
python3 -m pytest
```

**What to look at first:**

- [docs/design.md](docs/design.md): why it's built this way, and the choices behind it.
- [esim_tool_manager/tools.toml](esim_tool_manager/tools.toml): every tool fact, with where each one came from.
- [tests/](tests/): 130 tests. Each test name reads like a sentence.
- The repository's **Actions** tab: the tests on Windows, Ubuntu and macOS, and a full real
  install in fresh Ubuntu 24.04 and 26.04.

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

![the action log after installing four tools](docs/images/actions_log.svg)

## Adding a new tool

Every tool fact (names, version commands, minimum versions, packages, download links) lives in
one file, [esim_tool_manager/tools.toml](esim_tool_manager/tools.toml). The Python code reads
it and has no tool names in it.

To add a tool, copy an existing `[tools.<id>]` block and change the facts. When a new Ubuntu
version comes out, you add a block like `[tools.kicad.ubuntu."28.04"]`. No Python changes
are needed for either one.

## Running the tests

```bash
pip install pytest ruff
pytest              # all 130 tests, in about two seconds
pytest -v           # the same, with each test's name
ruff check .        # code style check
```

The tests never install or run real programs. They replace the one function that runs outside
commands (`commands.run_command`) with a fake.

GitHub Actions runs the tests on Windows, Ubuntu and macOS with Python 3.11 and 3.14. It also
does a full real install of all five tools in fresh Ubuntu 24.04 and 26.04 containers, then
checks that `status` says they are all ready and that `update` finds nothing left to do.

## How the code is laid out

```text
esim-tool-manager/
├── esim_tool_manager/          the tool itself
│   ├── tools.toml              every tool fact (the data)
│   ├── tool_list.py            reads tools.toml
│   ├── system_info.py          which computer is this?
│   ├── commands.py             runs other programs (the only place that does)
│   ├── version_check.py        finds and judges versions
│   ├── installers.py           makes and runs install and update plans
│   ├── logbook.py              writes the log
│   ├── cli.py                  the commands you type
│   ├── __main__.py             lets "python -m esim_tool_manager" work
│   └── __init__.py             marks the folder as a Python package
├── tests/                      one test file for each code file
├── docs/
│   ├── design.md               the design document
│   └── images/                 the terminal pictures used in these docs
├── .github/workflows/tests.yml GitHub runs the tests after every push
├── pyproject.toml              how pip installs it, plus pytest and ruff settings
└── README.md                   this file
```

To read the code, start at `tools.toml` and go down the list. Each file only uses the ones
above it.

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
