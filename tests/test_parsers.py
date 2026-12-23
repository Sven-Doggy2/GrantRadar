from datetime import date

from conftest import FIX
from radar.parsers import moe_cms, moe_scholarship, ntpc_bulletin, taipei_rss, yda_pathfinder

BASE = "https://depart.moe.edu.tw/ED2500/News.aspx?n=3F253F03F59F45C6&sms=58469D93A12EB21B"


def test_moe_cms_table_and_paging():
    items, nxt = moe_cms.parse_list((FIX / "moe_news.html").read_text("utf-8"), BASE, "moe_foreign_gov", "教育部", "moe")
    assert len(items) == 3
    assert items[0]["title"] == "教育部115年赴韓國研習韓語文交換獎學金甄選簡章"
    assert items[0]["published"] == date(2026, 5, 12)
    assert items[0]["pdf_url"].startswith("https://depart.moe.edu.tw/ED2500/Common/HitCount.ashx")
    assert items[2]["pdf_url"] and items[2]["title"] == "德國學術交流總署獎學金"
    assert nxt == "https://depart.moe.edu.tw/ED2500/News.aspx?n=3F253F03F59F45C6&page=2&PageSize=20"


def test_moe_scholarship_only_brochures():
    items = moe_scholarship.parse((FIX / "moe_scholarship.html").read_text("utf-8"), "https://www.scholarship.moe.gov.tw/scholarship")
    titles = [i["title"] for i in items]
    assert titles == ["116年留學獎學金甄試簡章及行政契約書將於115年12月底公布", "115年留學獎學金甄試簡章及行政契約書"]
    assert items[1]["pdf_url"].endswith(".pdf") and items[1]["published"] == date(2025, 12, 29)


def test_taipei_rss_keeps_only_student_abroad_calls():
    items = taipei_rss.parse((FIX / "taipei_rss.xml").read_text("utf-8"))
    assert [i["title"] for i in items] == ["【公告】臺北市116學年度國際交換學生學習實施計畫"]
    assert items[0]["default_city"] == "臺北市"
    assert "u=Y" in items[0]["pdf_url"]  # 選「實施計畫」那份附件，不是申請表


def test_yda_overview():
    items, status = yda_pathfinder.parse((FIX / "yda_1517.html").read_text("utf-8"),
                                         "https://twpathfinder.yda.gov.tw/overview1517", "overview1517")
    assert status["deadline"] == date(2026, 11, 30) and status["extended"] == date(2026, 12, 10)
    assert len(items) == 2
    a, b = items
    assert a["code"] == "MJ-1-1" and a["country"] == "美國" and a["quota"] == "9"
    assert a["pdf_url"] == "https://twpathfinder.yda.gov.tw/overview_pdf/1002"
    assert a["period_start"] == date(2027, 4, 10)
    assert a["deadline"] == date(2026, 12, 10) and "部分計畫延長" in a["deadline_note"]
    assert a["fixed_conditions"][0]["type"] == "any"
    assert any(c["type"] == "economic" for c in b["fixed_conditions"])


def test_ntpc_bulletin_filters_teachers():
    items = ntpc_bulletin.parse((FIX / "ntpc_bulletin.html").read_text("utf-8"), "https://example/newsp")
    assert len(items) == 1 and items[0]["default_city"] == "新北市"
    assert items[0]["published"] == date(2026, 10, 8)
    assert "申請資格" in items[0]["text"]


def test_moe_cms_title_include_keeps_raw_count(monkeypatch):
    from radar import collect, fetch
    monkeypatch.setattr(fetch, "get", lambda url: (FIX / "moe_news.html").read_text("utf-8"))
    src = {"id": "moe_eu", "type": "moe_cms", "organizer": "教育部", "url": BASE, "max_pages": 1,
           "title_include": "簡章"}
    items, raw = collect.collect(src)
    assert raw == 3  # 過濾前筆數，避免把「全被過濾」誤判成來源改版
    assert items and all("簡章" in i["title"] for i in items)
    assert "德國學術交流總署獎學金" not in [i["title"] for i in items]
