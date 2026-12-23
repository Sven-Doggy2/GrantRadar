from datetime import date

import pytest

from conftest import FIX
from radar import collect, fetch, pipeline
from radar.parsers import html_generic

BASE = "https://www.mofa.gov.tw/News.aspx?n=95&sms=73"


def test_find_links_keeps_only_calls_on_same_site():
    links = html_generic.find_links((FIX / "generic_list.html").read_text("utf-8"), BASE, "青年大使")
    titles = [x["title"] for x in links]
    # 名單公告、心得分享不是徵件；別的網站的連結不收
    assert titles == ["外交部2026年「國際青年大使交流計畫」開放報名", "2026年農業青年大使甄選簡章(PDF)"]
    assert links[0]["published"] == date(2026, 3, 31)
    assert links[0]["url"] == "https://www.mofa.gov.tw/News_Content.aspx?n=95&s=1"
    assert links[1]["is_pdf"] and links[1]["published"] == date(2026, 8, 1)


def test_page_text_and_plan_pdf():
    html = (FIX / "generic_page.html").read_text("utf-8")
    text = html_generic.page_text(html)
    assert "設籍本市滿3個月" in text and "網站選單" not in text and "var x" not in text
    base = "https://youth.kcg.gov.tw/Resource_Content.aspx?n=38"
    assert html_generic.find_plan_pdf(html, base) == "https://youth.kcg.gov.tw/Download.ashx?u=def&n=uvw"


def _fake_get(url, **kw):
    if "News.aspx" in url:
        return (FIX / "generic_list.html").read_text("utf-8")
    if "Resource_Content" in url:
        return (FIX / "generic_page.html").read_text("utf-8")
    return "<html><body><main><p>本計畫受理報名至115年4月30日止，對象為18至35歲青年。</p></main></body></html>"


def test_collect_html_links_and_page(monkeypatch):
    monkeypatch.setattr(fetch, "get", _fake_get)
    items, raw = collect.collect({"id": "mofa", "type": "html_links", "organizer": "外交部", "url": BASE,
                                  "include": "青年大使"})
    assert raw > 0 and len(items) == 2
    assert "115年4月30日" in items[0]["text"] and items[1]["pdf_url"].endswith("plan.pdf")
    items, raw = collect.collect({"id": "kcg", "type": "html_page", "organizer": "高雄市政府青年局",
                                  "name": "國際研修補助", "default_city": "高雄市",
                                  "url": "https://youth.kcg.gov.tw/Resource_Content.aspx?n=38"})
    assert raw == 1 and items[0]["kind"] == "page" and items[0]["default_city"] == "高雄市"


@pytest.fixture
def tmpdata(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "DATA", tmp_path / "data")
    monkeypatch.setattr(pipeline, "SITE", tmp_path / "site")
    return tmp_path


def test_page_source_rereads_after_closing(tmpdata):
    text = {"v": "申請期間：自115年7月15日起至同年11月30日止受理申請。"}

    def col(src):
        return [{"source": "kcg", "organizer": "高雄", "title": "國際研修補助", "url": "https://k/p",
                 "text": text["v"], "kind": "page"}], 1

    src = [{"id": "kcg", "type": "html_page"}]
    pipeline.run(src, col, today=date(2026, 12, 23), do_links=False)
    r = next(iter(pipeline.load("rounds.json", {}).values()))
    assert r["deadline"] == "2026-11-30" and r["status"] == "closed"
    text["v"] = "申請期間：自116年7月15日起至同年11月30日止受理申請。"  # 隔年同一頁更新
    pipeline.run(src, col, today=date(2027, 7, 20), do_links=False)
    r = next(iter(pipeline.load("rounds.json", {}).values()))
    assert r["deadline"] == "2027-11-30" and r["status"] == "open"


def test_tolerate_waits_for_consecutive_failures(tmpdata):
    def broken(src):
        raise RuntimeError("timeout")

    src = [{"id": "kcg", "type": "html_page", "tolerate": 3}]
    flags = [bool(pipeline.run(src, broken, today=date(2026, 12, 20 + i), do_links=False)["anomalies"])
             for i in range(3)]
    assert flags == [False, False, True]
    ok = lambda s: ([{"source": "kcg", "organizer": "x", "title": "t", "url": "https://k/p", "text": "", "kind": "page"}], 1)
    pipeline.run(src, ok, today=date(2026, 12, 23), do_links=False)
    assert pipeline.load("sources_state.json", {})["kcg"]["fail_streak"] == 0


def test_custom_call_words(monkeypatch):
    html = ('<html><body><ul><li>2026-01-10 <a href="/fe2026">法國在台協會 2026 年留法精英獎學金 France Excellence</a></li>'
            '</ul></body></html>')
    monkeypatch.setattr(fetch, "get", lambda url: html if url.endswith("bourses") else "<main>x</main>")
    src = {"id": "cf", "type": "html_links", "organizer": "法國在台協會", "url": "https://t.example/bourses",
           "include": "留法精英"}
    assert collect.collect(src)[0] == []  # 預設徵件用語找不到
    items, _ = collect.collect({**src, "call": "獎學金"})
    assert [i["title"] for i in items] == ["法國在台協會 2026 年留法精英獎學金 France Excellence"]


def test_unreachable_host_is_skipped_for_rest_of_run(monkeypatch):
    import requests
    calls = []

    def boom(url, **kw):
        calls.append(url)
        raise requests.ConnectionError("timed out")

    monkeypatch.setattr(fetch, "_dead", set())
    monkeypatch.setattr(fetch, "_conn_fails", {})
    monkeypatch.setattr(fetch, "allowed", lambda url: True)
    monkeypatch.setattr(fetch, "_wait", lambda host: None)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    monkeypatch.setattr(fetch._session, "get", boom)
    for path in ("a", "b", "c"):  # 連續三次都連不上才算整站掛掉
        with pytest.raises(fetch.FetchError):
            fetch.get(f"https://slow.example/{path}")
    assert len(calls) == 9
    with pytest.raises(fetch.FetchError):
        fetch.get("https://slow.example/d")  # 之後同一網站不再連線
    assert len(calls) == 9
    assert fetch.status("https://slow.example/c") == 0



def test_one_timeout_does_not_block_host(monkeypatch):
    import requests

    class Ok:
        status_code, text, encoding, apparent_encoding = 200, "ok", "utf-8", "utf-8"

    seq = iter([requests.ConnectionError("x")] * 3 + [Ok()])

    def flaky(url, **kw):
        r = next(seq)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(fetch, "_dead", set())
    monkeypatch.setattr(fetch, "_conn_fails", {})
    monkeypatch.setattr(fetch, "allowed", lambda url: True)
    monkeypatch.setattr(fetch, "_wait", lambda host: None)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    monkeypatch.setattr(fetch._session, "get", flaky)
    with pytest.raises(fetch.FetchError):
        fetch.get("https://moe.example/big.pdf")  # 單一大檔逾時
    assert fetch.get("https://moe.example/list") == "ok"  # 同站其他頁照抓
