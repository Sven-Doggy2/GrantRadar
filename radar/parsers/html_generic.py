"""通用網頁來源：各單位網站版型不同，這裡只用「連結文字＋附近日期」與「頁面全文」，不依賴特定版型。

- html_links：公告列表頁。只留標題符合 include（主題）且符合 call（徵件用語）的連結，
  每則再抓內頁全文與第一份簡章 PDF。
- html_page：單一計畫頁（單位每年更新同一頁）。整頁全文＋第一份簡章 PDF 當作一筆。
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from ..dates import parse_date
from .common import RESULT, TEACHER, clean, soup

# 徵件用語：沒有這些字的多半是活動成果、新聞，不是可以申請的公告
CALL = re.compile(r"徵求|徵件|徵選|招募|報名|甄選|申請|受理|開放|起跑|開跑|簡章")
# 附件優先順序：簡章、計畫、要點類的 PDF
PLAN_FILE = re.compile(r"簡章|計畫|計劃|要點|須知|辦法|公告")
_PDF = re.compile(r"\.pdf\b|[（(]\s*pdf\s*[)）]|\bpdf\b", re.I)
_DROP_TAGS = ("script", "style", "noscript", "nav", "header", "footer", "form", "svg")


def page_text(html: str) -> str:
    """網頁轉純文字（去掉選單、頁首頁尾、程式碼）。"""
    s = soup(html)
    for t in s(_DROP_TAGS):
        t.decompose()
    main = s.find("main") or s.find(id=re.compile("content|main", re.I)) or s.body or s
    lines = [clean(x) for x in main.get_text("\n").splitlines()]
    return "\n".join(x for x in lines if x)


def _is_pdf(a) -> bool:
    label = " ".join([a.get_text(" ", strip=True), a.get("title") or "", a["href"]])
    return bool(_PDF.search(label))


def find_plan_pdf(html: str, base_url: str) -> str | None:
    """頁面上第一份簡章／計畫 PDF；沒有就第一份 PDF。"""
    pdfs = []
    for a in soup(html).find_all("a", href=True):
        if _is_pdf(a):
            label = clean(a.get_text(" ", strip=True) + " " + (a.get("title") or ""))
            pdfs.append((label, urljoin(base_url, a["href"])))
    hit = next((h for t, h in pdfs if PLAN_FILE.search(t)), None)
    return hit or (pdfs[0][1] if pdfs else None)


def _row_date(a):
    """連結所在的列（tr / li / 上兩層）裡的第一個日期。"""
    node = a
    for _ in range(3):
        node = node.parent
        if node is None:
            break
        d = parse_date(clean(node.get_text(" ", strip=True)))
        if d:
            return d
        if node.name in ("tr", "li", "article"):
            break
    return None


def find_links(html: str, base_url: str, include: str, call: re.Pattern = CALL, same_site: bool = True) -> list[dict]:
    """列表頁裡標題符合主題與徵件用語的連結（去重）。"""
    inc = re.compile(include)
    host = urlparse(base_url).netloc
    out, seen = [], set()
    for a in soup(html).find_all("a", href=True):
        title = clean(a.get("title") or a.get_text(" ", strip=True))
        if not title or not inc.search(title) or not call.search(title):
            continue
        if RESULT.search(title) or TEACHER.search(title):
            continue
        href = urljoin(base_url, a["href"])
        if same_site and urlparse(href).netloc != host:
            continue
        if href in seen:
            continue
        seen.add(href)
        out.append({"title": title, "url": href, "published": _row_date(a), "is_pdf": _is_pdf(a)})
    return out


def count_links(html: str) -> int:
    """列表頁上的連結數：0 代表抓到空頁或改版。"""
    return len(soup(html).find_all("a", href=True))
