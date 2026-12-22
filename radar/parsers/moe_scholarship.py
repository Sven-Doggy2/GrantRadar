"""教育部留學獎學金甄試網站 https://www.scholarship.moe.gov.tw/scholarship 的「各項公告」。

每則公告：標題（h4）＋內文＋「發佈日期 YYYY-MM-DD」＋（可能有）簡章 PDF 連結。
只收標題含「簡章」的公告（徵件），其他是結果與後續作業。
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from ..dates import parse_date
from .common import clean, soup


def parse(html: str, base_url: str) -> list[dict]:
    s = soup(html)
    items = []
    for h in s.find_all(["h4", "h5"]):
        title = clean(h.get_text())
        if "簡章" not in title:
            continue
        block = h.parent
        text = block.get_text("\n", strip=True)
        m = re.search(r"發[佈布]日期\s*(\d{4}-\d{1,2}-\d{1,2})", text)
        pub = parse_date(m.group(1)) if m else None
        pdf = None
        for a in block.find_all("a", href=True):
            if a["href"].lower().endswith(".pdf"):
                pdf = urljoin(base_url, a["href"])
                break
        items.append({
            "source": "moe_scholarship", "organizer": "教育部", "title": title, "published": pub,
            "url": base_url, "pdf_url": pdf, "text": text, "kind": "degree",
            "purpose": ["degree"],
        })
    return items
