# Design of the eSim Tool Manager

This page explains how the tool manager is built, and why.
How to run it is in the [README](../README.md).

## In one minute

- eSim needs five other programs. Today one long script installs them, and if one step fails,
  everything stops.
- This tool **checks** each program's real version, **installs** what's missing, **updates**
  what's old, and **logs** every change. That's four of the task's six requirements.
- It uses only Python's standard library, so it runs on a fresh computer with nothing
  installed first.
- Every tool fact lives in one data file, `tools.toml`. A new Ubuntu version means editing that
  file, not the code.
- It is careful with your computer: it shows the commands first (`--dry-run`), asks before each
  change, never uninstalls, and checks the version again after every change.
- It has 130 automatic tests. I also tested it for real in fresh Ubuntu 24.04 and 26.04, and
  GitHub runs a full real install on every push.

## 1. The problem

eSim needs five other programs to work:

| Tool | What eSim uses it for |
|---|---|
| KiCad | Drawing circuits and circuit boards |
| Ngspice | Simulating analog circuits |
| GHDL | Running VHDL code (for eSim's NGHDL part) |
| Verilator | Running Verilog code fast (for eSim's NgVeri part) |
| Icarus Verilog | Simulating Verilog code |

Today, eSim installs all of them with one long script for each Ubuntu version. This has
three problems:

- If one step fails (no internet, apt busy, a package renamed), the whole script stops.
- You can't easily see which tools you have, or whether they're new enough.
- You can't install, fix or update just one tool. You have to run everything again.

## 2. Which requirements, and where they are

The task asks for any two of six requirements. This tool covers four:

| Requirement | How this tool meets it | Where in the code |
|---|---|---|
| 4. Dependency checker | `status` finds each tool, reads its real version, and says OK, missing, too old, or problem | `version_check.py` |
| 1. Installation | `install` picks the right packages for the system and Ubuntu version | `installers.py` |
| 2. Updates | `update` finds tools that have a newer version in apt, and upgrades them | `installers.py` |
| 5. User interface | A command line, a status table, `--json`, and a log of every change | `cli.py`, `logbook.py` |
| 3. Configuration | Not done. See section 13 | |
| 6. Extras | Partly: apt on Ubuntu, winget on Windows, and checking (not installing) on macOS | `system_info.py` |

I started with the checker on purpose. You can't install what's missing until you know what's
missing, and you can't update what you can't find. Install and update reuse the checker.

## 3. What it does, and what it doesn't

It does:

- Find each tool, read its real version, and check that it's new enough for eSim.
- Install or update one tool, or all of them.
- Work on a fresh computer, with nothing else installed first.
- Show the commands first, ask before each change, and keep a log.

It doesn't, on purpose:

- **Uninstall anything.** Removing packages can break other programs on the computer.
- **Have a window.** A command line was faster to build and test well. The `--json` output
  means a window can be added later without changing the core.
- **Change paths or environment variables.** That means editing a user's startup files, which
  is a lasting change that's easy to get wrong and hard to undo.

## 4. The big picture

```mermaid
flowchart TD
    user(["You type: esim-tm list / status / install / update"])
    cli["cli.py<br>talks to the user"]
    toollist["tool_list.py<br>reads the tool list"]
    system["system_info.py<br>which computer is this?"]
    version["version_check.py<br>finds and checks the version"]
    installers["installers.py<br>installs and updates"]
    logbook["logbook.py<br>writes the log"]
    commands["commands.py<br>the only part that runs other programs"]
    toml[("tools.toml<br>every tool fact")]
    logfile[("~/.esim/tool-manager/actions.log")]
    programs[["apt-get, winget, kicad-cli, ghdl, verilator, ..."]]

    user --> cli
    cli --> toollist
    cli --> system
    cli --> version
    cli --> installers
    cli --> logbook
    toollist --> toml
    version --> commands
    installers --> commands
    logbook --> logfile
    commands --> programs
```

Each part only uses the parts below it. No part reaches back up. So each part can be tested
alone, and changing one part rarely touches another.

## 5. The parts, one by one

**tools.toml** is the list of tools. It holds every fact about each tool: its name, the
command that shows its version, a pattern that picks the version number out of the text, the
oldest version eSim accepts, which packages to install, and where to download it by hand.

**tool_list.py** reads tools.toml and checks it for mistakes. For example, if someone types
`minimum_verison` (a spelling mistake), it stops with a clear message. Without this check, the
mistake would quietly switch off the version check for that tool.

**system_info.py** finds out four things about the computer: which system it is (Linux, Windows
or macOS), which Ubuntu version, which installer it has (apt or winget), and whether we are
already the admin user (root).

**commands.py** is the only part that runs other programs. Every command goes through its one
function, `run_command()`. So the safety rules are written once (section 10), and the tests only
need to fake this one function.

**version_check.py** checks one tool. It runs the tool's version command, picks the version
number out of the text, and compares it with the minimum. It compares versions as numbers, part
by part, so `10.0` counts as newer than `9`. (Compared as text, "10.0" would come first, the way
"a" comes before "b".)

**installers.py** works in two steps. First it makes a **plan**: the list of commands for this
computer. Then it **runs** the plan. Because these are separate, a dry run just prints the plan,
and the tests can check the plan without running anything. Install and update both use the same
runner. Only the plan is different.

**logbook.py** writes one line per install or update to `~/.esim/tool-manager/actions.log`. If it
can't write the file, it shows a warning and carries on. The change has already happened, so a
log problem shouldn't look like a failure.

**cli.py** is the only part that talks to the user. It reads what was typed, asks the other parts
for answers, asks "Install X? [y/N]", and prints the results.

## 6. What happens when you type `esim-tm install ghdl`

This is the whole path, step by step, on Ubuntu 24.04 as a normal user:

1. **cli.py** reads the command, and **tool_list.py** loads `tools.toml`.
2. **system_info.py** finds: Linux, Ubuntu 24.04, apt, not root.
3. **version_check.py** looks for the `ghdl` program. It isn't there, so the answer is "missing".
4. **installers.py** makes the plan:
   - `sudo apt-get update`
   - `sudo apt-get install -y ghdl-llvm`
   - if that fails: `sudo apt-get install -y ghdl-gcc`
5. **cli.py** asks "Install GHDL? [y/N]". The user types `y`.
6. **installers.py** runs each step through **commands.py**. apt shows its own progress live.
7. **logbook.py** writes: `install  ghdl  worked  GHDL is installed.`
8. **version_check.py** checks GHDL again. It prints "Version 4.1.0 works with eSim", and the
   command ends with exit code 0.

Here is a real run of the same steps, for Icarus Verilog in a fresh Ubuntu 26.04 container.
(apt's own progress lines are folded into one grey line.)

![install iverilog: ask, refresh apt, install, check again](images/install_iverilog.svg)

Step 8 matters. apt saying "done" isn't proof. The tool only says "ready" after the real version
passes the check.

## 7. How update works

1. Run `apt-get update` **once**, so apt knows the newest versions. (Once for all tools, not once
   per tool, because it is slow.)
2. For each installed tool, ask `apt-cache policy <package>`. Its answer has two lines that
   matter: `Installed:` (what you have) and `Candidate:` (what apt would install now).
3. If they're different, there's a newer version. Show both, and ask before upgrading.
4. Upgrade with `apt-get install --only-upgrade`. The `--only-upgrade` part means "upgrade what's
   installed, and never install anything new". So for GHDL I can safely list both `ghdl-llvm` and
   `ghdl-gcc`, and apt only touches the one you have.
5. Check the version again, and write `update` to the log.

Two small details:

- apt-cache is run as `env LC_ALL=C apt-cache policy`, so it always answers in English. On a
  computer set to another language, "Installed:" would be translated and the tool couldn't find it.
- Debian version numbers like `4.1.0+dfsg-0ubuntu2.1` are hard to compare correctly. I don't
  compare them myself. apt's "Candidate" is already the version apt thinks is best, so if it's
  different from what's installed, that's the update.

I tested this for real: I installed an older GHDL (`4.1.0+dfsg-0ubuntu2`) in Ubuntu 24.04, and
`update` found and installed `4.1.0+dfsg-0ubuntu2.1`. Running it again said "No newer version".

![update ghdl on Ubuntu 24.04: newer version found, upgraded, checked again](images/update_ghdl.svg)

## 8. Choices I made, and what I didn't pick

| Question | My choice | What I didn't pick, and why |
|---|---|---|
| Window or command line? | Command line first, with `--json` for a window later | A PyQt window now. It takes longer to build and test, and it needs PyQt installed first |
| Extra libraries? | Only Python's standard library | `requests`, `rich`, `PyYAML`. Each one must be installed before the tool can run, and the tool's job is to run on a fresh computer |
| Where do tool facts go? | One TOML file | Writing them in the Python code. Then every new Ubuntu means a code change. YAML needs an extra library. JSON doesn't allow comments |
| How to find a version? | Run the tool and read what it prints | Asking apt (`dpkg`). That only works on Ubuntu and Debian, and it misses tools installed by hand |
| Remember what's installed? | No. Ask the computer every time | A saved list. It goes out of date as soon as the user installs or removes something without this tool |
| Run commands straight away? | Make a plan, then run it | Running directly. Then a dry run and the tests would each need their own copy of the logic |
| How do the parts talk? | Python objects inside, JSON outside | Text lines like `installed\|kicad\|/usr/bin/kicad`. They break when a value has a `\|` in it, and every reader must write its own parser |

## 9. Why the tool list is a separate file

Tool facts change much more often than the program's logic. A new Ubuntu version, a new KiCad
version or a renamed package should mean changing one line in a data file, not changing code.

For example, to support Ubuntu 28.04 you would add `"28.04"` to the list of supported versions,
and maybe a KiCad rule for 28.04. The Python code and its tests stay the same.

TOML can be read with Python 3.11's built-in `tomllib`, and it allows comments, so each fact in
the file says where it came from.

## 10. Safety

The tool installs system software with admin rights, so mistakes matter. These rules are built in:

- **Commands are lists of words, never one long string.** Text like `; rm -rf /` stays plain text
  and can never run as a command.
- **`--dry-run`** shows every command and changes nothing.
- **It asks before each change.** If there's no keyboard (inside a script), it takes that as "no".
  You have to type `--yes` to skip the question on purpose.
- **`sudo` only when needed.** If you're already root (as in Docker), it isn't added.
- **`apt-get update` runs first.** On a fresh Ubuntu, apt's list is empty or old, and apt would say
  "Unable to locate package" even for real packages.
- **If a step fails, it stops** and says what to do next.
- **It checks again after every change.**
- **It never uninstalls anything.**

## 11. When things go wrong

The tool expects these problems, and shows a plain message instead of a Python error:

| Problem | What the user sees |
|---|---|
| A tool isn't installed | "Not found on this computer." and the download page |
| A tool is too old | "Version 4.038 is too old. eSim needs 5.0 or newer." |
| GHDL uses the mcode backend | "GHDL uses the 'mcode' backend, and eSim's NGHDL cannot work with it..." and how to fix it |
| No internet, or apt is busy | "Could not get ready to install ... Check your internet connection. If another install is running, wait for it to finish." |
| A program hangs | It's stopped after a time limit, with a message saying so |
| A tool name is mistyped | "unknown tool spice. Known: kicad, ngspice, ..." and exit code 2 |
| tools.toml has a mistake | The exact key or line that's wrong, and exit code 3 |
| The log can't be written | A warning. The install still counts |

## 12. Checks made just for eSim

These rules come from eSim 2.6's own install scripts (`install-eSim.sh` and `install-nghdl.sh`).

**KiCad needs a different version on each Ubuntu.** Ubuntu 24.04 only has KiCad 7, but eSim needs
9 there, so the tool first adds KiCad's official package source (a "PPA"). Ubuntu 25.04 has KiCad
8, which eSim accepts there. Ubuntu 26.04 already has KiCad 9.

On Ubuntu 24.04, a dry run shows the extra PPA steps before the KiCad install:

![KiCad dry run on Ubuntu 24.04, with the PPA steps](images/kicad_dry_run.svg)

**GHDL must not use "mcode".** GHDL comes in three kinds: mcode, llvm and gcc. eSim's NGHDL only
works with llvm or gcc. So the tool installs `ghdl-llvm`, tries `ghdl-gcc` if that fails, and never
installs the plain `ghdl` package, which can bring in mcode.

**Verilator must be version 5 or newer.** Ubuntu 22.04 only has version 4, which is one reason
22.04 isn't supported.

**Some tools end with an error code even when they print their version fine.** So the version check
reads the printed text, and doesn't give up just because of the error code.

## 13. Testing, and the bugs it found

I test at three levels:

1. **Unit tests (130 of them).** They swap the real `run_command` for a fake that gives back saved
   real output, like `Verilator 5.020 2024-01-01`. They finish in about two seconds, work on any
   computer, and never install anything. Most features are tested three ways: it works, it's
   missing, and it's too old or strange.
2. **Docker, by hand.** Real installs of Icarus Verilog and GHDL, and a real GHDL update, in fresh
   Ubuntu 24.04 and 26.04 containers. Both as root and as a normal user who needs `sudo`.
3. **GitHub Actions.** On every push, the unit tests run on Windows, Ubuntu and macOS, with Python
   3.11 and 3.14. A second job installs all five tools for real in fresh Ubuntu 24.04 and 26.04,
   then checks that `status` says they're all ready and `update` finds nothing left to do.

The real tests found bugs the unit tests couldn't:

- **GHDL mcode wasn't caught.** I looked for "mcode code generator", which old GHDL prints. GHDL 4
  and 5 print "static elaboration, mcode JIT code generator" instead, so a broken GHDL showed as
  OK. I checked what llvm and gcc GHDL print on Ubuntu 24.04 and 26.04. Neither ever says "mcode",
  so the check now looks for just that one word.
- **Lines came out in the wrong order.** When the output went to a file or a CI log, "Running:
  apt-get update" appeared *after* apt's own lines. Python was holding the line back. Printing it
  with `flush=True` fixed it.
- **An answer without a keyboard looked broken.** With no keyboard, "Skipped." appeared on the same
  line as the question. One extra empty `print()` fixed it.

## 14. Compared with the earlier tool manager

eSim already has an earlier tool manager on the `feature/tool-manager-integration` branch. I read it
to learn from it, and wrote my own code from scratch. My design tries to fill these gaps:

| Earlier tool manager | This design |
|---|---|
| On Linux, checks that a tool exists, but not its version | Reads the real version and compares it with what eSim needs |
| Install ignores the version, and doesn't run `apt-get update` first | Follows the rules for each Ubuntu version, runs `apt-get update` first, and checks again after |
| The tool list is written in four or more places, and some versions are old | One tool list in tools.toml, with a note on where each fact came from |
| Its parts talk using text lines | Python objects inside, JSON outside |
| Saves its data next to the code | Writes only a log, in `~/.esim/tool-manager/` |

## 15. How to extend it

- **A new tool:** add one `[tools.<id>]` block to tools.toml, copying an existing one. No code.
- **A new Ubuntu version:** add it to `supported_ubuntu_versions`, plus any tool rules for it. No code.
- **A new installer (like Homebrew):** add one plan-maker function in installers.py. The runner, the
  questions, the log and the check-again step all work for it without changes.
- **A window:** run `esim-tm status --json` and draw the result. The core stays the same.

## 16. Limits, and what I'd do next

What it can't do yet:

- Uninstall tools.
- Install anything except KiCad automatically on Windows, or update anything on Windows. Those get
  a download link.
- Check eSim's own copy of ngspice (45.2, built inside NGHDL). It only checks the normal one.
- Treat Linux Mint and other Ubuntu-based systems as Ubuntu.
- Remove `ghdl-mcode` for you. It tells you, and you remove it by hand.
- Set paths or environment variables (requirement 3).
- Stop apt from asking a question in rare cases, because it doesn't set `DEBIAN_FRONTEND`. This
  never happened in my tests.

What I'd build next, in this order:

1. A **small window** (PyQt) that reads `status --json` and shows the table with Install and
   Update buttons.
2. **Updates on Windows** with `winget upgrade`, once I can test it on a real Windows machine.
3. **More installers** (Homebrew, Chocolatey).
4. A **check for eSim's own ngspice** inside NGHDL.
