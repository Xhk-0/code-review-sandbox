#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Meituan review collector for the daily report pipeline.

Background: the PC "customer reviews" page is a Flutter canvas app; its review
list comes from the ordinary HTTP endpoint /gw/customer/comment/list.  The old
collector required the page to have already issued that request.  When the tab
sat on the rating view, it failed every day and an operator had to run
_mt_open_1219.py + _mt_direct_api.py by hand.

This version keeps the browser only as a credential source:
  1. Read acctId/wmPoiId/token from a Meituan tab URL or from the tab's
     performance resource entries (the same source the manual fallback used).
  2. Call the comment/list endpoint directly (urllib, token in the query) and
     write the same JSON shape that reviews.py consumes.
  3. If no credential or no valid API response, exit non-zero and never write
     an empty file (so "could not fetch" is not recorded as "zero reviews").

Usage:
  python src/mt_reviews.py 2026-12-05
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

from mt_review_support import (
    build_payload,
    cred_candidates,
    extract_cred,
    fetch_direct,
    is_meituan_url,
    make_opener,
)

PORT = int(os.environ.get("MT_CDP_PORT", "9223"))
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "mt_reviews"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_CRED_ATTEMPTS = 8

RES_JS = """(function(){
  var L=performance.getEntriesByType('resource').map(function(x){return x.name;})
    .filter(function(u){return u.indexOf('/gw/')>=0 && u.indexOf('token=')>=0;});
  return JSON.stringify(L.slice(-60));
})()"""


def _load_cdp():
    scripts = Path.home() / ".workbuddy" / "skills" / "computer-operator" / "scripts"
    sys.path.insert(0, str(scripts))
    import _cdp  # noqa: E402
    return _cdp


def _list_tabs():
    with urllib.request.urlopen(
            "http://127.0.0.1:%d/json/list" % PORT, timeout=5) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def _meituan_tabs(tabs):
    return [
        tab for tab in tabs
        if tab.get("type") == "page" and is_meituan_url(tab.get("url") or "")
    ]


def _walk_frames(node):
    yield node["frame"]
    for child in node.get("childFrames") or []:
        yield from _walk_frames(child)


def _collect_credentials(tabs):
    """Gather unique credentials, preferring live page resources over tab URLs."""
    resource_candidates: list[dict] = []
    url_candidates: list[dict] = []

    def add(target, cred):
        if cred and cred not in target:
            target.append(cred)

    for tab in _meituan_tabs(tabs):
        add(url_candidates, extract_cred(tab.get("url") or ""))

    cdp = None
    try:
        cdp = _load_cdp()
    except Exception:
        cdp = None

    if cdp is not None:
        for tab in _meituan_tabs(tabs):
            ws_url = tab.get("webSocketDebuggerUrl")
            if not ws_url:
                continue
            client = None
            try:
                client = cdp.CDP(PORT, ws_url, timeout=60)
                client.call("Page.enable")
                tree = client.call("Page.getFrameTree")
                for frame in _walk_frames(tree["frameTree"]):
                    if not is_meituan_url(frame.get("url") or ""):
                        continue
                    try:
                        ctx = client.call(
                            "Page.createIsolatedWorld", frameId=frame["id"],
                            worldName="mtcred", grantUniveralAccess=True)
                        result = client.call(
                            "Runtime.evaluate", expression=RES_JS,
                            contextId=ctx["executionContextId"],
                            returnByValue=True, awaitPromise=True, timeout=30)
                        raw = (result.get("result") or {}).get("value") or "[]"
                        urls = json.loads(raw)
                    except Exception:
                        continue
                    for cred in cred_candidates(urls):
                        add(resource_candidates, cred)
            except Exception:
                continue
            finally:
                if client is not None:
                    client.close()

    candidates: list[dict] = []
    for cred in resource_candidates + url_candidates:
        if cred not in candidates:
            candidates.append(cred)
    return candidates


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args or not DATE_RE.match(args[0].strip()):
        print(__doc__)
        return 2
    try:
        day = datetime.strptime(args[0].strip(), "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        print("[MT] 日期无效：%s" % args[0])
        return 2

    try:
        tabs = _list_tabs()
    except Exception as exc:
        print("[MT] 无法读取浏览器标签列表(127.0.0.1:%d)：%s" % (PORT, type(exc).__name__))
        return 2

    try:
        candidates = _collect_credentials(tabs)
    except Exception as exc:
        print("[MT] 扫描美团标签页凭据失败：%s" % type(exc).__name__)
        candidates = []
    if not candidates:
        print("[MT] NO_CRED：没有在美团标签页或 performance 资源里找到 acctId/wmPoiId/token")
        return 2
    print("[MT] 已取得 %d 组候选凭据（值已隐藏）" % len(candidates))

    opener = make_opener()
    result = None
    for index, cred in enumerate(candidates[:MAX_CRED_ATTEMPTS], 1):
        items, reachable, pages, errors = fetch_direct(
            cred, day, opener=opener, max_pages=12)
        if reachable:
            result = (items, pages)
            print("[MT] 直连接口可用（候选 %d，收到 %d 页）" % (index, pages))
            break
        print("[MT] 候选 %d 直连未返回有效数据：%s"
              % (index, "; ".join(errors[:2]) or "unknown"))

    if result is None:
        print("[MT] 全部候选凭据直连失败，未落盘")
        return 1
    items, pages = result

    payload = build_payload(day, items)
    fp = OUT / (day + ".json")
    OUT.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[MT] 已写出 %s（近30天差评 %d 条，%s 当日 %d 条，%d 页）"
          % (fp, len(items), day, len(payload["bad"]), pages))
    return 0


if __name__ == "__main__":
    sys.exit(main())
