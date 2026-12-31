import os
import shutil
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIM_DIR = ROOT / "tools" / "gh_proxy_shim"

FAKE_REAL = """#!/usr/bin/env bash
printf "HTTPS_PROXY=%s\\n" "${HTTPS_PROXY:-}"
printf "HTTP_PROXY=%s\\n" "${HTTP_PROXY:-}"
printf "NO_PROXY=%s\\n" "${NO_PROXY:-}"
printf "ARGS=%s\\n" "$*"
"""


def _make_shim(tmp_path):
    real = tmp_path / "gh-real.exe"
    real.write_text(FAKE_REAL, encoding="utf-8", newline="\n")
    real.chmod(real.stat().st_mode | stat.S_IEXEC)
    shim = tmp_path / "gh"
    shutil.copyfile(SHIM_DIR / "gh", shim)
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    return shim


def test_bash_shim_sets_process_proxy(tmp_path):
    shim = _make_shim(tmp_path)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path)}
    proc = subprocess.run(
        ["bash", str(shim), "api", "user"], env=env, capture_output=True, text=True, check=True
    )
    out = proc.stdout
    assert "HTTPS_PROXY=http://127.0.0.1:28090" in out
    assert "HTTP_PROXY=http://127.0.0.1:28090" in out
    assert "NO_PROXY=127.0.0.1,localhost,::1" in out
    assert "ARGS=api user" in out


def test_bash_shim_preserves_existing_proxy(tmp_path):
    shim = _make_shim(tmp_path)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_path),
        "HTTPS_PROXY": "http://127.0.0.1:9999",
    }
    proc = subprocess.run(
        ["bash", str(shim), "repo", "view"], env=env, capture_output=True, text=True, check=True
    )
    out = proc.stdout
    assert "HTTPS_PROXY=http://127.0.0.1:9999" in out
    assert "HTTP_PROXY=http://127.0.0.1:28090" in out
    assert "ARGS=repo view" in out


def test_bash_shim_custom_proxy_url(tmp_path):
    shim = _make_shim(tmp_path)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_path),
        "GH_PROXY_URL": "http://127.0.0.1:12345",
    }
    proc = subprocess.run(
        ["bash", str(shim), "auth", "status"], env=env, capture_output=True, text=True, check=True
    )
    assert "HTTPS_PROXY=http://127.0.0.1:12345" in proc.stdout


def test_cmd_shim_contract():
    text = (SHIM_DIR / "gh.cmd").read_text(encoding="utf-8").lower()
    assert "gh-real.exe" in text
    assert "https_proxy" in text
    assert "http_proxy" in text
    assert "http://127.0.0.1:28090" in text
    assert "gh_proxy_url" in text
