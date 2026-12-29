"""DSH daily schedule time normalization contract."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "src" / "kb_viz_evolution_runtime.mjs"
NODE = next(
    (value for value in (
        shutil.which("node"),
        r"C:\workbyddyhuanjing\env\node24\node-v24.22.3-win-x64\node.exe",
    ) if value and Path(value).is_file()),
    None,
)


@pytest.mark.skipif(NODE is None, reason="Node.js is required for the runtime helper test")
def test_normalize_daily_time_accepts_hhmm_and_hhmmss():
    script = r"""
const r = await import(process.argv[1]);
console.log(JSON.stringify({
  short: r.normalizeDailyTime('09:00'),
  full: r.normalizeDailyTime('09:00:30'),
  midnight: r.normalizeDailyTime('00:00'),
  bad: [
    r.normalizeDailyTime('9:00'),
    r.normalizeDailyTime('24:00'),
    r.normalizeDailyTime('09:60'),
    r.normalizeDailyTime(''),
  ],
}));
"""
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script, RUNTIME.as_uri()],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["short"] == "09:00:00"
    assert result["full"] == "09:00:30"
    assert result["midnight"] == "00:00:00"
    assert result["bad"] == ["", "", "", ""]


def test_host_passes_normalized_time_to_schedule():
    host = (ROOT / "src" / "kb_viz_host.js").read_text(encoding="utf-8")
    assert "normalizeDailyTime(cfg.dailyEvolutionTime)" in host
    assert "daily: { time, time_zone: timeZone }" in host


def test_host_injects_schedule_for_cold_start_and_avoids_ctx_property_fallback():
    host = (ROOT / "src" / "kb_viz_host.js").read_text(encoding="utf-8")
    assert "export const inject = ['webServer', 'tools', 'systemPrompt', 'sessions', 'schedule'];" in host
    assert "ctx.get?.(name) ?? ctx[name]" not in host
    assert "return ctx.get?.(name);" in host
