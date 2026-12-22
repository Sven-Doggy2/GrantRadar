"""新北市政府教育局「電子公告」（JavaScript 頁面，需用 Playwright 開啟後解析）。

以關鍵字搜尋：newsp?operator=base64([{"key":"kw","name":"關鍵字搜尋","value":"海外留學"}])
每則公告是 <li><button>，裡面依序是：公告期間（YYYY-MM-DD~YYYY-MM-DD）、分類、學制、對象、標題、內文。
列表沒有附件連結，所以卡片連到搜尋結果頁，條件多半要「請看簡章」。
"""
from __future__ import annotations

import base64
import json
import re
from urllib.parse import quote

from ..dates import parse_date
from .common import clean, is_student_abroad, soup

BASE = "https://esa.ntpc.edu.tw/module/elec-bulletin/module/elec-bulletin/ap/newsp"
KEYWORDS = ["海外留學", "出國一年", "交換學生", "國際交流", "出國"]


def search_url(keyword: str) -> str:
    op = [{"key": "kw", "name": "關鍵字搜尋", "value": keyword}]
    b64 = base64.b64encode(json.dumps(op, ensure_ascii=False, separators=(",", ":")).encode()).decode()
    return f"{BASE}?operator={quote(b64)}"


def parse(html: str, page_url: str) -> list[dict]:
    s = soup(html)
    items = []
    for li in s.find_all("li"):
        btn = li.find("button")
        if not btn:
            continue
        parts = [clean(x.get_text(" ", strip=True)) for x in btn.find_all(recursive=False)]
        parts = [p for p in parts if p]
        if len(parts) < 2:
            continue
        head = parts[0]
        m = re.match(r"(\d{4}-\d{2}-\d{2})", head)
        if not m:
            continue
        title = parts[1]
        if not is_student_abroad(title):
            continue
        body = "\n".join(p.get_text(" ", strip=True) for p in btn.find_all("p"))
        if "學生" not in head and not re.search(r"國中|高中職", head):
            continue
        items.append({
            "source": "ntpc_doe", "organizer": "新北市政府教育局", "title": title,
            "published": parse_date(m.group(1)), "url": page_url, "pdf_url": None,
            "text": body, "kind": "city",
            "default_city": None if "轉知" in title else "新北市",
        })
    return items
