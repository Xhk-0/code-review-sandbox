#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pure helpers for the Meituan review collector.

The collector runs inside the daily report pipeline.  The browser page may
stop on the rating view and never issue /gw/customer/comment/list, so the
collector must recover without an operator switching tabs by hand.  These
helpers stay free of browser/network work at import time so tests can cover
credential parsing, URL building and direct-API pagination with synthetic
values.
"""
from __future__ import annotations

import json
import ssl
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

DEFAULT_DAYS = 30
PAGE_SIZE = 20
MAX_PAGES = 12
DIRECT_API = "https://waimaieapp.meituan.com/gw/customer/comment/list"
COMMENT_TAG = "https://waimaieapp.meituan.com/frontweb/ffw/userComment_gw"
OUTER_HASH_PREFIX = "https://e.waimai.meituan.com/#"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/159.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://e.waimai.meituan.com/",
    "Origin": "https://e.waimai.meituan.com",
}


def _query_dict(value: str) -> dict:
    """Parse query parameters from a plain URL or an outer#inner hash URL."""
    inner = value.split("#", 1)[1] if "#" in value else value
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(inner).query, keep_blank_values=True))


def extract_cred(value: str) -> dict | None:
    """Return account credentials embedded in a Meituan URL, if complete."""
    query = _query_dict(value)
    acct, poi, token = query.get("acctId"), query.get("wmPoiId"), query.get("token")
    if acct and poi and token:
        return {"acctId": acct, "wmPoiId": poi, "token": token}
    return None


def is_meituan_url(value) -> bool:
    """True only when the URL host is meituan.com or a subdomain of it."""
    if not isinstance(value, str) or not value:
        return False
    try:
        host = (urllib.parse.urlsplit(value).hostname or "").lower()
    except ValueError:
        return False
    return host == "meituan.com" or host.endswith(".meituan.com")


def cred_candidates(urls) -> list[dict]:
    """Collect unique credentials, newest resource (last in list) first."""
    out: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for value in reversed(list(urls)):
        if not isinstance(value, str):
            continue
        cred = extract_cred(value)
        if cred is None:
            continue
        key = (cred["acctId"], cred["wmPoiId"], cred["token"])
        if key in seen:
            continue
        seen.add(key)
        out.append(cred)
    return out


def find_cred(urls) -> dict | None:
    found = cred_candidates(urls)
    return found[0] if found else None


def build_comment_hash_url(cred: dict) -> str:
    query = urllib.parse.urlencode({
        "acctId": cred["acctId"],
        "wmPoiId": cred["wmPoiId"],
        "token": cred["token"],
        "appType": "3",
        "source": "1",
    })
    return OUTER_HASH_PREFIX + COMMENT_TAG + "?" + query


def time_window(day: str, days: int = DEFAULT_DAYS) -> tuple[int, int]:
    target = datetime.strptime(day, "%Y-%m-%d")
    begin = int((target - timedelta(days=days)).timestamp())
    end = int((target + timedelta(days=1)).timestamp())
    return begin, end


def build_list_url(cred: dict, day: str, score: int, page: int,
                   days: int = DEFAULT_DAYS) -> str:
    begin, end = time_window(day, days)
    query = urllib.parse.urlencode({
        "ignoreSetRouterProxy": "true",
        "acctId": cred["acctId"],
        "wmPoiId": cred["wmPoiId"],
        "token": cred["token"],
        "appType": "3",
        "commScore": str(score),
        "commType": "-1",
        "hasContent": "-1",
        "periodType": "1",
        "beginTime": str(begin),
        "endTime": str(end),
        "pageNum": str(page),
        "pageSize": str(PAGE_SIZE),
        "onlyAuditNotPass": "0",
        "source": "1",
    })
    return DIRECT_API + "?" + query


def map_item(raw: dict) -> dict:
    return {
        "id": raw.get("id"),
        "date": (raw.get("createTime") or "")[:10],
        "star": raw.get("productScore") or raw.get("orderCommentScore") or raw.get("tasteScore"),
        "taste": raw.get("tasteScore"),
        "packaging": raw.get("packagingScore"),
        "delivery": raw.get("deliveryCommentScore"),
        "body": ((raw.get("comment") or "") or "").strip(),
        "has_appeal": bool(raw.get("hasAppeal")),
        "comment_type": raw.get("commentType"),
    }


def make_opener():
    """Direct opener: no proxy (browser traffic does not need one) and normal TLS."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )


def fetch_direct(cred, day, days=DEFAULT_DAYS, opener=None, max_pages=MAX_PAGES,
                 timeout=30):
    """Fetch comment pages directly.

    Returns ``(items, reachable, pages, errors)``.  ``reachable`` is True only
    after a valid JSON envelope with a ``data`` object was seen, so an
    auth/network failure is never mistaken for "zero reviews".
    """
    opener = opener or make_opener()
    items: list[dict] = []
    seen: set = set()
    errors: list[str] = []
    reachable = False
    pages = 0

    for score in (3, 4):
        page = 1
        while page <= max_pages:
            url = build_list_url(cred, day, score, page, days)
            try:
                with opener.open(urllib.request.Request(url, headers=HEADERS),
                                 timeout=timeout) as response:
                    text = response.read().decode("utf-8", "replace")
            except Exception as exc:  # noqa: BLE001 - short reason, never the URL
                errors.append("score=%d page=%d %s" % (score, page, type(exc).__name__))
                break
            pages += 1
            try:
                payload = json.loads(text)
            except Exception:  # noqa: BLE001
                errors.append("score=%d page=%d bad-json" % (score, page))
                break
            data = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(data, dict):
                errors.append("score=%d page=%d no-data" % (score, page))
                break
            reachable = True
            rows = data.get("list") or []
            if not rows:
                break
            for raw in rows:
                if not isinstance(raw, dict):
                    continue
                key = raw.get("id")
                if key in seen:
                    continue
                seen.add(key)
                items.append(map_item(raw))
            if len(rows) < PAGE_SIZE:
                break
            page += 1

    items.sort(key=lambda item: item.get("date") or "", reverse=True)
    return items, reachable, pages, errors


def build_payload(day: str, items: list[dict], days: int = DEFAULT_DAYS) -> dict:
    begin, end = time_window(day, days)
    bad = [item for item in items if item.get("date") == day]
    return {
        "date": day,
        "collected_at": datetime.now().strftime("%Y-%m-%dT%H:%M+08:00"),
        "total_scanned": len(items),
        "window": {"begin": str(begin), "end": str(end)},
        "items": items,
        "bad": bad,
        "_source": (
            "美团 PC 顾客评价·外卖评价列表接口 /gw/customer/comment/list"
            "（mt_reviews.py 自动兜底：浏览器未触发评价列表时，从页面资源取 "
            "acctId/wmPoiId/token 后 Python 直连；commScore=3/4，pageSize=20）"
        ),
        "_note": "接口窗口为近 %d 天；差评按 createTime 归日。commScore=3 与 4 返回同一批，已按 id 去重。" % days,
    }
