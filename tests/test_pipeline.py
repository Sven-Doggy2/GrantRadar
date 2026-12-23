from datetime import date

import pytest

from conftest import FIX
from radar import pipeline
from radar.parsers import moe_cms, taipei_rss, yda_pathfinder

BASE = "https://depart.moe.edu.tw/ED2500/News.aspx?n=3F253F03F59F45C6&sms=58469D93A12EB21B"
TEXTS = {
    "BBB": (FIX / "moe_poland_115.txt").read_text("utf-8"),
    "u=Y": (FIX / "taipei_115_plan.txt").read_text("utf-8"),
}


def fake_pdf(url):
    for k, v in TEXTS.items():
        if k in url:
            return v, url
    raise RuntimeError("404")


def fake_collect(src):
    if src["type"] == "moe_cms":
        items, _ = moe_cms.parse_list((FIX / "moe_news.html").read_text("utf-8"), BASE, src["id"], "教育部", "moe")
        return items, len(items)
    if src["type"] == "taipei_rss":
        xml = (FIX / "taipei_rss.xml").read_text("utf-8")
        return taipei_rss.parse(xml), 3
    if src["type"] == "yda_pathfinder":
        items, _ = yda_pathfinder.parse((FIX / "yda_1517.html").read_text("utf-8"),
                                        "https://twpathfinder.yda.gov.tw/overview1517", "overview1517")
        for i in items:
            i["source"] = src["id"]
        return items, len(items)
    if src["type"] == "broken":
        return [], 0
    raise RuntimeError("boom")


SRCS = [
    {"id": "moe_foreign_gov", "type": "moe_cms"},
    {"id": "taipei_doe", "type": "taipei_rss"},
    {"id": "yda_pathfinder_1517", "type": "yda_pathfinder"},
]


@pytest.fixture
def tmpdata(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "DATA", tmp_path / "data")
    monkeypatch.setattr(pipeline, "SITE", tmp_path / "site")
    return tmp_path


def test_full_run(tmpdata):
    rep = pipeline.run(SRCS, fake_collect, today=date(2026, 2, 1), get_pdf_text=fake_pdf, do_links=False)
    assert not rep["anomalies"]
    rounds = pipeline.load("rounds.json", {})
    by_title = {r["title"]: r for r in rounds.values()}
    pl = by_title["教育部辦理115年波蘭政府獎學金甄選簡章"]
    assert pl["deadline"] == "2026-03-20" and pl["status"] == "open" and pl["channel"] == "school"
    ko = by_title["教育部115年赴韓國研習韓語文交換獎學金甄選簡章"]
    assert ko["pdf_error"] and ko["status"] == "rolling"  # 簡章讀不到 → 不排除，列在依公告
    assert all(c["parsed"] is False for c in ko["conditions"] if c["type"] in ("level", "age"))
    assert "德國學術交流總署獎學金" not in by_title  # 111 年公告，已超過三年 → 自動刪除
    tp = by_title["【公告】臺北市116學年度國際交換學生學習實施計畫"]
    # 測試資料把 115 學年度簡章掛在 2026-10 的公告上：截止日早於公告日 → 品質檢查擋下，改列「依公告」
    assert tp["deadline"] is None and tp["status"] == "rolling"
    lv = next(c for c in tp["conditions"] if c["type"] == "level")
    assert lv["value"] == ["jh9", "sh1", "sh2"]
    yda = by_title["美國矽谷多元治理行動(MJ-1-1)"]
    assert yda["deadline"] == "2026-12-10" and yda["country"] == "美國"
    assert pipeline.compute_status(yda, date(2026, 12, 22)) == "closed"
    assert (tmpdata / "site" / "data.json").exists()
    # 補助地點：標題、國家欄位都讀得出來；網站資料附上區域對照
    loc = lambda r: next(c for c in r["conditions"] if c["type"] == "location")
    assert loc(pl)["value"] == ["波蘭"] and loc(ko)["value"] == ["韓國"] and loc(yda)["value"] == ["美國"]
    import json
    site = json.loads((tmpdata / "site" / "data.json").read_text("utf-8"))
    assert "德國" in site["labels"]["regions"]["歐洲"]


def test_status_rules():
    r = {"title": "x", "deadline": "2026-03-20", "opens": "2026-03-01"}
    assert pipeline.compute_status(r, date(2026, 2, 1)) == "upcoming"
    assert pipeline.compute_status(r, date(2026, 3, 10)) == "closing"
    assert pipeline.compute_status(r, date(2026, 3, 20)) == "closing"  # 截止當天仍可報名
    assert pipeline.compute_status(r, date(2026, 3, 21)) == "closed"
    assert pipeline.compute_status({"title": "114年波蘭", "published": "2026-01-01"}, date(2026, 2, 1)) == "closed"


def test_three_year_retention(tmpdata):
    pipeline.run(SRCS[:1], fake_collect, today=date(2026, 2, 1), get_pdf_text=fake_pdf, do_links=False)
    rep = pipeline.run([], fake_collect, today=date(2029, 3, 21), get_pdf_text=fake_pdf, do_links=False)
    rounds = pipeline.load("rounds.json", {})
    assert "教育部辦理115年波蘭政府獎學金甄選簡章" not in {r["title"] for r in rounds.values()}
    assert rep["deleted"] >= 1


def test_extension_logged(tmpdata):
    pipeline.run(SRCS[:1], fake_collect, today=date(2026, 2, 1), get_pdf_text=fake_pdf, do_links=False)
    TEXTS["BBB"] = TEXTS["BBB"].replace("115年3月20日前函送", "115年3月27日前函送")
    try:
        pipeline.run(SRCS[:1], fake_collect, today=date(2026, 2, 2), get_pdf_text=fake_pdf, do_links=False)
    finally:
        TEXTS["BBB"] = TEXTS["BBB"].replace("115年3月27日前函送", "115年3月20日前函送")
    rounds = pipeline.load("rounds.json", {})
    pl = next(r for r in rounds.values() if "波蘭" in r["title"] and "115" in r["title"])
    assert pl["deadline"] == "2026-03-27" and pl["extended_from"] == "2026-03-20"
    log = pipeline.load("change_log.json", [])
    assert any(c["field"] == "deadline" and c["old"] == "2026-03-20" for c in log)


def test_zero_items_is_anomaly_and_keeps_old_data(tmpdata):
    pipeline.run(SRCS[:1], fake_collect, today=date(2026, 2, 1), get_pdf_text=fake_pdf, do_links=False)
    n = len(pipeline.load("rounds.json", {}))
    rep = pipeline.run([{"id": "moe_foreign_gov", "type": "broken"}], fake_collect, today=date(2026, 2, 2),
                       get_pdf_text=fake_pdf, do_links=False)
    assert rep["anomalies"] and len(pipeline.load("rounds.json", {})) == n


def test_link_check_needs_three_failures(tmpdata):
    calls = {"n": 0}

    def down(url):
        calls["n"] += 1
        return 0

    for i in range(3):
        pipeline.run(SRCS[:1], fake_collect, today=date(2026, 2, 1 + i), get_pdf_text=fake_pdf,
                     do_links=True, status_fn=down)
        rounds = pipeline.load("rounds.json", {})
        pl = next(r for r in rounds.values() if "波蘭" in r["title"] and "115" in r["title"])
        assert pl.get("link_broken", False) == (i == 2)


def test_compilation_pdf_conditions_are_unparsed(tmpdata):
    def collect(src):
        items, _ = moe_cms.parse_list((FIX / "moe_news.html").read_text("utf-8"), BASE, src["id"], "教育部", "moe")
        for i in items:
            i["compilation"] = True
        return items, len(items)
    pipeline.run([{"id": "moe_overseas_asia", "type": "moe_cms"}], collect, today=date(2026, 2, 1),
                 get_pdf_text=fake_pdf, do_links=False)
    rounds = pipeline.load("rounds.json", {})
    pl = next(r for r in rounds.values() if "波蘭" in r["title"])
    assert pl["deadline"] is None
    assert all(not c["parsed"] for c in pl["conditions"] if c["type"] in ("level", "age"))


def test_city_values_normalized_in_conditions():
    item = {"source": "x", "title": "t", "url": "https://a", "fixed_conditions": [
        {"type": "city", "op": "in", "value": ["台中市"], "hard": True, "snippet": "", "parsed": True, "rule": "f"}]}
    out = pipeline.build_conditions(item, None)
    assert next(c for c in out if c["type"] == "city")["value"] == ["臺中市"]


def test_source_channel_overrides_text_guess():
    ex = {"conditions": [{"type": "channel", "op": "eq", "value": "self", "hard": False, "snippet": "",
                          "parsed": True, "rule": "default_self"}]}
    item = {"source": "icdf", "title": "t", "url": "https://a", "channel": "school"}
    out = pipeline.build_conditions(item, ex)
    ch = [c for c in out if c["type"] == "channel"]
    assert len(ch) == 1 and ch[0]["value"] == "school"
