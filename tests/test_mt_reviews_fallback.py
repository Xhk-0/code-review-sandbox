"""Meituan review collector fallback contracts (synthetic data only)."""
from __future__ import annotations

import json
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import mt_review_support as support  # noqa: E402

CRED = {"acctId": "acct-demo", "wmPoiId": "poi-demo", "token": "token demo/+=="}


def test_extract_cred_from_plain_and_hash_urls():
    query = urllib.parse.urlencode(CRED)
    assert support.extract_cred(support.DIRECT_API + "?" + query) == CRED
    assert support.extract_cred(
        support.OUTER_HASH_PREFIX + support.COMMENT_TAG + "?" + query) == CRED
    assert support.extract_cred("https://example.invalid/?acctId=a") is None


def test_is_meituan_url_requires_a_real_host():
    assert support.is_meituan_url("https://e.waimai.meituan.com/#x")
    assert support.is_meituan_url("https://waimaieapp.meituan.com/gw/customer/comment/list")
    assert support.is_meituan_url("https://meituan.com/path")
    assert not support.is_meituan_url("https://meituan.com.evil.example/path")
    assert not support.is_meituan_url("https://evil.example/?next=meituan.com")
    assert not support.is_meituan_url("https://evil.example/#https://meituan.com/path")
    assert not support.is_meituan_url("not a url")


def test_cred_candidates_newest_first_and_dedupes():
    older = "https://waimaieapp.meituan.com/gw/x?acctId=a&wmPoiId=p&token=old"
    latest = ("https://e.waimai.meituan.com/#https://waimaieapp.meituan.com/gw/x"
              "?acctId=a&wmPoiId=p&token=new")
    other = "https://waimaieapp.meituan.com/gw/x?acctId=b&wmPoiId=q&token=t2"
    found = support.cred_candidates([older, "not a url", latest, latest, other])
    assert [item["token"] for item in found] == ["t2", "new", "old"]


def test_build_urls_keep_encoded_values():
    cred = {"acctId": "acct demo", "wmPoiId": "poi+1", "token": "t/+=="}
    comment = support.build_comment_hash_url(cred)
    inner = comment.split("#", 1)[1]
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(inner).query))
    assert comment.startswith(support.OUTER_HASH_PREFIX + support.COMMENT_TAG + "?")
    assert q["acctId"] == "acct demo" and q["wmPoiId"] == "poi+1"
    assert q["token"] == "t/+==" and q["appType"] == "3" and q["source"] == "1"

    url = support.build_list_url(cred, "2026-12-05", 3, 2, days=30)
    qs = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert url.startswith(support.DIRECT_API + "?")
    assert qs["commScore"] == "3" and qs["pageNum"] == "2"
    assert qs["pageSize"] == str(support.PAGE_SIZE) == "20"
    assert qs["acctId"] == "acct demo" and qs["wmPoiId"] == "poi+1"
    begin, end = support.time_window("2026-12-05", 30)
    assert qs["beginTime"] == str(begin) and qs["endTime"] == str(end)


class _FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeOpener:
    def __init__(self, pages):
        self.pages = pages
        self.requests = []

    def open(self, request, timeout=30):
        qs = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))
        key = (qs["commScore"], qs["pageNum"])
        self.requests.append(key)
        return _FakeResponse({"data": {"list": self.pages.get(key, [])}})


def _row(index, day="2026-12-05"):
    return {
        "id": "r%d" % index,
        "createTime": day + " 12:00:00",
        "productScore": 2,
        "tasteScore": 2,
        "packagingScore": 1,
        "deliveryCommentScore": 1,
        "comment": " demo review %d " % index,
        "hasAppeal": False,
        "commentType": 1,
    }


def test_fetch_direct_paginates_dedupes_and_maps_fields():
    pages = {("3", "1"): [_row(i) for i in range(1, 21)],
             ("3", "2"): [_row(20), _row(21), _row(22)]}
    pages[("4", "1")] = [_row(i) for i in range(1, 21)]
    pages[("4", "2")] = [_row(20), _row(21), _row(22)]
    opener = _FakeOpener(pages)

    items, reachable, fetched, errors = support.fetch_direct(
        CRED, "2026-12-05", opener=opener)
    assert reachable is True and errors == [] and fetched == 4
    assert [x["id"] for x in items] == ["r%d" % i for i in range(1, 23)]
    assert items[0]["date"] == "2026-12-05"
    assert items[0]["star"] == 2 and items[0]["body"] == "demo review 1"
    assert opener.requests == [("3", "1"), ("3", "2"), ("4", "1"), ("4", "2")]


def test_fetch_direct_does_not_treat_failure_as_zero():
    class _Boom:
        def open(self, request, timeout=30):
            raise OSError("network down")

    items, reachable, pages, errors = support.fetch_direct(
        CRED, "2026-12-05", opener=_Boom())
    assert items == [] and reachable is False and pages == 0
    assert errors and "OSError" in errors[0]


def test_build_payload_shape_and_bad_filter():
    payload = support.build_payload("2026-12-05", [
        {"id": "1", "date": "2026-12-05"},
        {"id": "2", "date": "2026-12-04"},
    ])
    assert payload["date"] == "2026-12-05"
    assert payload["total_scanned"] == 2 and len(payload["bad"]) == 1
    assert payload["bad"][0]["id"] == "1"
    assert set(payload["window"]) == {"begin", "end"}


def test_main_refuses_missing_credentials_without_writing(monkeypatch, tmp_path, capsys):
    import mt_reviews

    monkeypatch.setattr(mt_reviews, "OUT", tmp_path)
    monkeypatch.setattr(mt_reviews, "_list_tabs", lambda: [])
    monkeypatch.setattr(mt_reviews, "_collect_credentials", lambda tabs: [])
    monkeypatch.setattr(sys, "argv", ["mt_reviews.py", "2026-12-05"])
    assert mt_reviews.main() == 2
    assert not (tmp_path / "2026-12-05.json").exists()
    assert "NO_CRED" in capsys.readouterr().out


def test_main_writes_payload_when_direct_fetch_succeeds(monkeypatch, tmp_path):
    import mt_reviews

    monkeypatch.setattr(mt_reviews, "OUT", tmp_path)
    monkeypatch.setattr(
        mt_reviews, "_list_tabs",
        lambda: [{"type": "page", "url": "https://x.invalid"}])
    monkeypatch.setattr(mt_reviews, "_collect_credentials", lambda tabs: [CRED])
    monkeypatch.setattr(mt_reviews, "make_opener", lambda: object())
    monkeypatch.setattr(
        mt_reviews, "fetch_direct",
        lambda *a, **k: ([{"id": "1", "date": "2026-12-05"}], True, 1, []),
    )
    monkeypatch.setattr(sys, "argv", ["mt_reviews.py", "2026-12-05"])
    assert mt_reviews.main() == 0
    payload = json.loads((tmp_path / "2026-12-05.json").read_text(encoding="utf-8"))
    assert payload["date"] == "2026-12-05" and payload["total_scanned"] == 1
    assert payload["bad"][0]["id"] == "1"


def test_collector_source_contract():
    src = (ROOT / "src" / "mt_reviews.py").read_text(encoding="utf-8")
    assert "from mt_review_support import" in src
    assert "cred_candidates" in src and "fetch_direct" in src
    assert "_load_cdp" in src
    assert "值已隐藏" in src
