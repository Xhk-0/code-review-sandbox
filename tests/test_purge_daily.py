"""purge-daily.ps1 contract: catch up stale days, batch trash pruning."""
from __future__ import annotations

import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "purge-daily.ps1"
PWSH = shutil.which("pwsh") or shutil.which("powershell")

pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell is not installed")


def _run(root, target, retention=3):
    return subprocess.run(
        [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPT),
         "-Root", str(root), "-Date", target, "-RetentionDays", str(retention)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )


def test_script_is_ascii_and_has_batch_contract():
    raw = SCRIPT.read_bytes()
    text = raw.decode("ascii")  # PowerShell 5.1 safe
    assert "Version : 1.1.0" in text
    assert "[int]$BatchSize = 50" in text
    assert "Remove-TreeInBatches" in text
    assert "-gt 50" in text
    assert "-Recurse -File -Force" in text
    assert "$d.Name" in text and "$dateValue" in text


def test_purge_catches_up_stale_days_and_batches_large_trash(tmp_path):
    today = date.today()
    target = today - timedelta(days=1)
    retention = 3
    cutoff = today - timedelta(days=retention)

    daily = tmp_path / "daily"
    daily.mkdir()
    stale = target - timedelta(days=5)
    kept_by_cutoff = target - timedelta(days=2)  # exactly the retention cutoff
    future = target + timedelta(days=1)         # today; must stay
    for value in (stale, kept_by_cutoff, target, future):
        folder = daily / value.isoformat()
        folder.mkdir()
        (folder / "record.json").write_text("{}", encoding="utf-8")
    (daily / "not-a-date").mkdir()
    (daily / "not-a-date" / "keep.txt").write_text("keep", encoding="utf-8")

    trash = tmp_path / "_trash"
    trash.mkdir()
    old_name = (cutoff - timedelta(days=2)).isoformat()
    old_tree = trash / old_name / "nested" / "deep"
    old_tree.mkdir(parents=True)
    for index in range(130):
        (old_tree / ("f%03d.txt" % index)).write_text("x", encoding="utf-8")
    recent_name = (cutoff + timedelta(days=1)).isoformat()
    recent = trash / recent_name
    recent.mkdir()
    (recent / "keep.txt").write_text("keep", encoding="utf-8")

    result = _run(tmp_path, target.isoformat(), retention)
    assert result.returncode == 0, result.stdout + result.stderr

    # target and one older day survive in _trash; the day beyond retention is
    # moved and then pruned in the same run.
    assert not (daily / target.isoformat()).exists()
    assert (trash / target.isoformat()).is_dir()
    assert not (daily / kept_by_cutoff.isoformat()).exists()
    assert (trash / kept_by_cutoff.isoformat()).is_dir()
    assert not (daily / stale.isoformat()).exists()
    assert not (trash / stale.isoformat()).exists()

    # today's folder and non-date entries are never touched.
    assert (daily / future.isoformat()).is_dir()
    assert (daily / "not-a-date" / "keep.txt").is_file()

    # expired trash was pruned; the 130-file tree took three file batches plus
    # one directory batch (no single Remove-Item call saw more than 50 items).
    assert not (trash / old_name).exists()
    assert (trash / recent_name / "keep.txt").is_file()
    log = (tmp_path / "_system" / "logs" / ("purge-%s.log" % target.isoformat())).read_text(
        encoding="utf-8")
    assert "batch=50" in log
    assert ("pruned %s files=130 dirs=2 batches=4" % old_name) in log
    assert ("moved %s" % (daily / stale.isoformat())) in log
