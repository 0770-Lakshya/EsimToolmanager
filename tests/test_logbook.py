"""Tests for logbook.py. Each test writes to its own temporary folder, never to the real ~/.esim."""

from pathlib import Path

import pytest

from esim_tool_manager.logbook import write_action


def test_first_action_makes_the_folder_and_the_file(tmp_path: Path) -> None:
    log_file = tmp_path / ".esim" / "tool-manager" / "actions.log"
    write_action("install", "ghdl", True, "GHDL is installed.", log_file=log_file)
    line = log_file.read_text(encoding="utf-8")
    assert "install" in line
    assert "ghdl" in line
    assert "worked" in line
    assert line.endswith("GHDL is installed.\n")


def test_new_actions_are_added_and_old_ones_are_kept(tmp_path: Path) -> None:
    log_file = tmp_path / "actions.log"
    write_action("install", "ghdl", True, "GHDL is installed.", log_file=log_file)
    write_action("install", "kicad", False, "Could not install KiCad.", log_file=log_file)
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert "failed" in lines[1]


def test_log_that_cannot_be_written_gives_a_warning_not_a_crash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A folder with the log's name can't be opened as a file, so writing fails.
    log_file = tmp_path / "actions.log"
    log_file.mkdir()
    write_action("install", "ghdl", True, "GHDL is installed.", log_file=log_file)
    assert "Warning: could not write the log" in capsys.readouterr().err
