"""Tests for fdx_cli.py."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_FDX = ROOT / "tests" / "fixtures" / "sample.fdx"


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "fdx_cli.py"), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def test_missing_file_exits_nonzero():
    res = _run_cli("does-not-exist.fdx")
    assert res.returncode == 1
    assert "not found" in res.stderr.lower()


def test_malformed_xml_exits_nonzero(tmp_path):
    bad = tmp_path / "bad.fdx"
    bad.write_text("<FinalDraft><unclosed>", encoding="utf-8")
    res = _run_cli(str(bad))
    assert res.returncode == 1
    assert "error" in res.stderr.lower()


def test_doctype_xml_exits_nonzero(tmp_path):
    xxe = tmp_path / "xxe.fdx"
    xxe.write_text('<?xml version="1.0"?><!DOCTYPE foo><FinalDraft/>', encoding="utf-8")
    res = _run_cli(str(xxe))
    assert res.returncode == 1


def test_sample_fdx_has_no_empty_character_cues():
    res = _run_cli(str(SAMPLE_FDX), "--scenes", "--characters")
    assert res.returncode == 0
    assert "   (1 scenes)" not in res.stdout
    assert "ALEX" in res.stdout
    assert "CLAIRE" in res.stdout
