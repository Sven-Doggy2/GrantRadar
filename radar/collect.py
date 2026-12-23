"""依來源類型抓列表頁，回傳 (原始項目, 原始筆數)。原始筆數用來偵測來源改版（抓到 0 筆）。"""
from __future__ import annotations

import re

from . import fetch
from .parsers import html_generic, moe_cms, moe_scholarship, ntpc_bulletin, taipei_rss, yda_pathfinder


def collect(src: dict, renderer_factory=fetch.Renderer) -> tuple[list[dict], int]:
    t = src["type"]
    if t == "moe_cms":
        items, url, pages = [], src["url"], 0
        while url and pages < src.get("max_pages", 2):
            html = fetch.get(url)
            got, url = moe_cms.parse_list(html, url, src["id"], src["organizer"], "moe")
            for g in got:
                g["compilation"] = bool(src.get("compilation"))
            items += got
            pages += 1
        raw = len(items)  # 過濾前的筆數：用來偵測改版，不受標題過濾影響
        if src.get("title_include"):  # 例如只留「簡章」，錄取名單、契約書不是徵件
            pat = re.compile(src["title_include"])
            items = [i for i in items if pat.search(i["title"])]
        return items, raw
    if t == "moe_scholarship":
        html = fetch.get(src["url"])
        items = moe_scholarship.parse(html, src["url"])
        raw = len(re.findall(r"發[佈布]日期", html))
        for it in items:
            it["source"] = src["id"]
        return items, raw
    if t == "taipei_rss":
        xml = fetch.get(src["url"])
        items = taipei_rss.parse(xml)
        raw = xml.count("<item>")
        for it in items:
            it["source"] = src["id"]
        return items, raw
    if t == "yda_pathfinder":
        items, raw = [], 0
        with renderer_factory() as r:
            html = r.open(src["url"], wait_selector="table tbody tr")
            seen = set()
            for _ in range(10):  # 一覽表在頁面內分頁
                got, status = yda_pathfinder.parse(html, src["url"], src["group"])
                new = [g for g in got if g["code"] not in seen]
                if not new:
                    break
                for g in new:
                    seen.add(g["code"])
                    g["source"] = src["id"]
                items += new
                if not _click_next(r):
                    break
                html = r.page.content()
            raw = len(items)
            if raw == 0 and "目前此計畫主題類別無計畫項目" in html:
                raw = -1  # 頁面明說沒有計畫：不算來源異常
        return items, raw
    if t == "ntpc_bulletin":
        items, raw, seen = [], 0, set()
        with renderer_factory() as r:
            for kw in ntpc_bulletin.KEYWORDS:
                url = ntpc_bulletin.search_url(kw)
                html = r.open(url, wait_selector="li button")
                try:
                    r.page.wait_for_function("!document.body.innerText.includes('資料載入中')", timeout=20000)
                    html = r.page.content()
                except Exception:
                    pass
                raw += html.count("<li")
                for it in ntpc_bulletin.parse(html, url):
                    if it["title"] in seen:
                        continue
                    seen.add(it["title"])
                    it["source"] = src["id"]
                    items.append(it)
        return items, raw
    if t == "html_page":
        html = _get_html(src, src["url"], renderer_factory)
        text = html_generic.page_text(html)
        if len(text) < 80:  # 幾乎沒有字：多半是要 JavaScript 或改版
            return [], 0
        item = _base_item(src)
        item.update(title=src["name"], program_title=src["name"], url=src["url"], text=text,
                    pdf_url=html_generic.find_plan_pdf(html, src["url"]), kind="page")
        return [item], 1
    if t == "html_links":
        html = _get_html(src, src["url"], renderer_factory)
        call = re.compile(src["call"]) if src.get("call") else html_generic.CALL  # 徵件用語可依來源改
        links = html_generic.find_links(html, src["url"], src["include"], call)[: src.get("max_items", 8)]
        items = []
        for ln in links:
            it = _base_item(src)
            it.update(title=ln["title"], url=ln["url"], published=ln["published"], kind="html")
            if ln["is_pdf"]:
                it["pdf_url"] = ln["url"]
            else:
                try:  # 內頁抓不到就只用標題，不讓整個來源失敗
                    inner = fetch.get(ln["url"])
                    it["text"] = html_generic.page_text(inner)
                    it["pdf_url"] = html_generic.find_plan_pdf(inner, ln["url"])
                except Exception:
                    pass
            items.append(it)
        return items, html_generic.count_links(html)
    raise ValueError(f"未知的來源類型：{t}")


def _get_html(src: dict, url: str, renderer_factory) -> str:
    if src.get("render"):  # 需要執行 JavaScript 的頁面
        with renderer_factory() as r:
            return r.open(url)
    return fetch.get(url)


def _base_item(src: dict) -> dict:
    it = {"source": src["id"], "organizer": src["organizer"]}
    for k in ("default_city", "channel", "purpose"):
        if src.get(k):
            it[k] = src[k]
    return it


def _click_next(r) -> bool:
    loc = r.page.get_by_role("link", name="下一頁")
    try:
        if loc.count() == 0:
            return False
        before = r.page.content()
        loc.first.click()
        r.page.wait_for_timeout(1500)
        return r.page.content() != before
    except Exception:
        return False
