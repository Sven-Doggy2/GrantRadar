from __future__ import annotations

import re
import unicodedata

from bs4 import BeautifulSoup

# 出國補助相關的標題關鍵字（縣市公告列表很雜，要先過濾）
ABROAD = re.compile(r"出國|海外|國際交換|交換學生|留學|國際參訪|見學|遊學|赴[\u4e00-\u9fff]{1,6}(?:研習|交流|進修|參訪)|國際交流")
# 名單、結果類公告不是徵件，不收
RESULT = re.compile(r"錄取名單|名單公告|錄取公告|甄選結果|審查結果|獲選名單|成果|說明會|講座")
# 給老師的研習、教師出國等，不是學生補助
TEACHER = re.compile(r"教師|校長|教職員|師培|代理|代課")


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def nfkc(s: str | None) -> str:
    """政府網站與 PDF 常用「相容表意字」（例如 U+F98E 年），外觀一樣但規則比對不到，先統一。"""
    return unicodedata.normalize("NFKC", s or "")


def clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", nfkc(s)).strip()


def is_student_abroad(title: str) -> bool:
    return bool(ABROAD.search(title)) and not RESULT.search(title) and not TEACHER.search(title)
