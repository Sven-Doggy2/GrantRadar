"""教育部青年發展署「青年百億海外圓夢基金」圓夢一覽表（JavaScript 載入，需 Playwright）。

/overview1517：海外翱翔組 15–未滿18歲或高中生
/overview1830：海外翱翔組 18–30歲（含年度旗艦計畫）

表格欄位：編號｜下載(/overview_pdf/ID)｜更新日期｜計畫名稱｜國家｜城市｜計畫主題類別｜主題｜圓夢期間｜名額｜圓夢機會簡述｜報名熱度
狀態列：「…報名已於 2026/11/30 中午 12:00 截止。」「延長報名已於 2026/12/10 中午 12:00 截止。」
"""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin

from ..dates import find_dates, parse_date
from ..extract import SH, _cond
from .common import clean, soup

GROUPS = {
    "overview1517": {
        "label": "海外翱翔組（15–未滿18歲或高中生）",
        # 年齡 15–未滿18，或是高中生：兩者符合其一即可
        "conditions": lambda: [{
            "type": "any", "hard": True, "parsed": True, "rule": "yda_group_1517",
            "snippet": "海外翱翔組15-未滿18歲或高中生",
            "items": [
                _cond("age", "range", {"min": 15, "max": 18, "max_inclusive": False}, True, "", True, "yda_group"),
                _cond("level", "in", list(SH), True, "", True, "yda_group"),
            ],
        }],
    },
    "overview1830": {
        "label": "海外翱翔組（18–30歲）",
        "conditions": lambda: [
            _cond("age", "range", {"min": 18, "max": 30, "max_inclusive": True}, True,
                  "海外翱翔組18-30歲", True, "yda_group_1830"),
            _cond("level", "in", None, True, "這一組只看年齡，不限身分", True, "yda_group_1830"),
        ],
    },
}


def _roc(x: date) -> str:
    return f"{x.year - 1911}年{x.month}月{x.day}日"


def parse_status(text: str) -> dict:
    """解析頁面上方的報名狀態文字。頁首選單也有「報名」字樣，所以只看「有日期」的那幾句。"""
    out = {"deadline": None, "extended": None, "opens": None, "text": ""}
    found = []
    for line in re.split(r"[。\n]", text):
        line = clean(line)
        if "報名" not in line or "熱度" in line:
            continue
        ds = [d for _, d in find_dates(line)]
        if not ds:
            continue
        found.append(line)
        if "延長" in line:
            out["extended"] = max(ds)
        elif out["deadline"] is None:
            out["deadline"] = ds[-1]
            if len(ds) >= 2:
                out["opens"] = ds[0]
    out["text"] = "。".join(found)[:200]
    return out


def parse_period(s: str) -> tuple[date | None, date | None, int | None]:
    ds = [d for _, d in find_dates(s)]
    m = re.search(r"共\s*(\d+)\s*[日天]", s)
    days = int(m.group(1)) if m else None
    return (ds[0] if ds else None), (ds[-1] if len(ds) > 1 else None), days


def parse(html: str, page_url: str, group_key: str) -> tuple[list[dict], dict]:
    s = soup(html)
    status = parse_status(s.get_text("\n", strip=True))
    g = GROUPS[group_key]
    items = []
    for tr in s.select("table tr"):
        tds = tr.find_all("td")
        if len(tds) < 11:
            continue
        cells = [clean(td.get_text(" ", strip=True)) for td in tds]
        code, _, updated, name, country, city, category, topic, period, quota, summary = cells[:11]
        a = tds[1].find("a", href=True)
        pdf = urljoin(page_url, a["href"]) if a else None
        start, end, days = parse_period(period)
        purpose = ["short"]
        if (days and days >= 60) or re.search(r"見習|實習|蹲點|智庫|培訓", name + topic + summary):
            purpose.append("internship")
        extra = []
        if "助力方案" in category:
            extra.append(_cond("economic", "note", "圓夢助力方案（適用對象請看簡章）", False, category, True, "yda_assist"))
        items.append({
            "source": "yda_pathfinder", "organizer": "教育部青年發展署（青年百億海外圓夢基金）",
            "title": f"{name}（{code}）", "program_title": f"青年百億海外圓夢基金 {g['label']}：{name}",
            "published": parse_date(updated), "url": page_url, "pdf_url": pdf, "kind": "yda",
            "country": country, "city_abroad": city, "category": category, "topic": topic,
            "period": period, "period_start": start, "period_end": end, "quota": quota,
            "summary": summary, "purpose": purpose, "channel": "self",
            # 延長報名只適用部分計畫，但頁面沒標是哪幾案；寧可多列，取較晚的日期並附註
            "deadline": status["extended"] or status["deadline"], "original_deadline": status["deadline"],
            "deadline_note": (f"原訂 {_roc(status['deadline'])} 截止，部分計畫延長至 {_roc(status['extended'])}，請以官方公告為準"
                              if status["extended"] and status["deadline"] else ""),
            "opens": status["opens"], "deadline_text": status["text"],
            "fixed_conditions": g["conditions"]() + extra,
            "code": code,
        })
    return items, status
