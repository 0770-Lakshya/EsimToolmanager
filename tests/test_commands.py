"""Tests for commands.py.

These run the Python that runs pytest (sys.executable) as the "outside program".
It's safe, it exists on every computer, and it installs nothing.
"""

import subprocess
import sys

import pytest

from esim_tool_manager.commands import CommandResult, run_command


def python_command(code: str) -> list[str]:
    """Return a command that runs a few lines of Python in a new process."""
    return [sys.executable, "-c", code]


def test_program_that_works_gives_its_output() -> None:
    result = run_command(python_command("print('Verilator 5.020')"))
    assert result.worked is True
    assert result.exit_code == 0
    assert result.output.strip() == "Verilator 5.020"


def test_error_output_is_caught_too() -> None:
    # Some tools print their version to stderr, so we must not lose it.
    result = run_command(python_command("import sys; print('GHDL 4.1.0', file=sys.stderr)"))
    assert "GHDL 4.1.0" in result.output


def test_program_that_fails_is_reported_with_its_exit_code() -> None:
    result = run_command(python_command("import sys; print('broken'); sys.exit(3)"))
    assert result.worked is False
    assert result.exit_code == 3
    assert "broken" in result.output


def test_missing_program_gives_a_clear_message() -> None:
    result = run_command(["esim-no-such-program-12345", "--version"])
    assert result == CommandResult(
        worked=False,
        output="Cannot find the program 'esim-no-such-program-12345'. "
        "It is not installed, or not on PATH.",
        exit_code=None,
    )


def test_slow_program_is_stopped_after_the_time_limit() -> None:
    result = run_command(python_command("import time; time.sleep(10)"), timeout=0.5)
    assert result.worked is False
    assert result.exit_code is None
    assert "did not finish within 0.5 seconds" in result.output


def test_program_that_cannot_start_gives_a_clear_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_command(["ngspice", "--version"])
    assert result == CommandResult(
        worked=False, output="Could not start 'ngspice': Permission denied"
    )


def test_strange_bytes_in_output_do_not_crash() -> None:
    # 0xFF is never valid UTF-8. It must become a replacement mark, not an error.
    result = run_command(python_command("import sys; sys.stdout.buffer.write(b'ok \\xff')"))
    assert result.worked is True
    assert result.output == "ok �"


def test_shell_symbols_are_passed_as_plain_text() -> None:
    # With shell=True, "; echo hacked" would run as a second command. Here it's just text.
    tricky_text = "hello; echo hacked && exit 1"
    result = run_command(python_command("import sys; print(sys.argv[1])") + [tricky_text])
    assert result.output.strip() == tricky_text


def test_show_output_sends_output_to_the_screen_not_the_result(
    capfd: pytest.CaptureFixture[str],
) -> None:
    # capfd catches what reaches the real screen, even from another program.
    # (capsys would miss it: it only sees Python's own print calls.)
    result = run_command(python_command("print('Fetched 15 MB in 3s (5 MB/s)')"), show_output=True)
    assert result.worked is True
    assert result.output == ""
    assert "Fetched 15 MB in 3s (5 MB/s)" in capfd.readouterr().out


def test_show_output_still_reports_a_failure() -> None:
    result = run_command(python_command("import sys; sys.exit(100)"), show_output=True)
    assert result.worked is False
    assert result.exit_code == 100


@pytest.mark.parametrize("bad_command", ["ngspice --version", [], ["ngspice", 5], None])
def test_command_that_is_not_a_list_of_text_is_refused(bad_command: object) -> None:
    with pytest.raises(ValueError, match="must be a list of text"):
        run_command(bad_command)  # type: ignore[arg-type]
