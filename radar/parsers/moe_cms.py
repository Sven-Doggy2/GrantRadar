"""教育部國際司（ASP.NET 政府網站 CMS）的 News.aspx / News2.aspx 表格列表。

表格每列：發布時間（民國）｜標題（文字＋「.pdf」連結，或標題本身是連結）｜公告單位（可無）
分頁：「下一頁」連結 News.aspx?n=...&page=2&PageSize=20
"""
from __future__ import annotations

from urllib.parse import urljoin

from ..dates import parse_date
from .common import clean, soup


def parse_list(html: str, base_url: str, source: str, organizer: str, kind: str) -> tuple[list[dict], str | None]:
    s = soup(html)
    items = []
    for tr in s.select("table tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        pub = parse_date(tds[0].get_text(" ", strip=True))
        if not pub:
            continue
        a = tds[1].find("a", href=True)
        title = clean(tds[1].get_text(" ", strip=True)).replace(".pdfpdf", "").replace(".pdf", "").strip()
        if not title or not a:
            continue
        href = urljoin(base_url, a["href"])
        is_pdf = ".pdf" in a.get_text("", strip=True).lower() or href.lower().endswith(".pdf") or "HitCount.ashx" in href
        items.append({
            "source": source, "organizer": organizer, "title": title, "published": pub,
            "url": base_url, "pdf_url": href if is_pdf else None,
            "detail_url": None if is_pdf else href, "kind": kind,
        })
    nxt = None
    for a in s.find_all("a", href=True):
        if a.get_text(strip=True) == "下一頁":
            nxt = urljoin(base_url, a["href"])
            break
    return items, nxt
