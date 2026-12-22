"""臺北市政府教育局「一般公告」RSS。

RSS 只留最近的公告，每天抓一次就不會漏；用標題關鍵字只留「學生出國」相關公告。
"""
from __future__ import annotations

import email.utils
import re
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup

from ..dates import TAIPEI

from .common import clean, is_student_abroad

PLAN = re.compile(r"計畫|簡章|實施|要點|須知|辦法")


def parse(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    items = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        if not is_student_abroad(title):
            continue
        link = clean(it.findtext("link"))
        desc_html = it.findtext("description") or ""
        pub = None
        pd = it.findtext("pubDate")
        if pd:
            try:
                pub = email.utils.parsedate_to_datetime(pd).astimezone(TAIPEI).date()
            except (TypeError, ValueError):
                pub = None
        d = BeautifulSoup(desc_html, "html.parser")
        pdfs = []
        for a in d.find_all("a", href=True):
            label = a.get("title") or a.get_text()
            if ".pdf" in (a.get_text() + a["href"]).lower():
                pdfs.append((label, a["href"]))
        pdf = next((h for t, h in pdfs if PLAN.search(t or "")), pdfs[0][1] if pdfs else None)
        items.append({
            "source": "taipei_doe", "organizer": "臺北市政府教育局", "title": title, "published": pub,
            "url": link, "pdf_url": pdf, "text": d.get_text("\n", strip=True), "kind": "city",
            "default_city": None if "轉知" in title else "臺北市",
        })
    return items
