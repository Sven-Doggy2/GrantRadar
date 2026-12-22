"""日期工具：民國/西元日期解析、台灣時區的「今天」。"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))


def today_taipei() -> date:
    return datetime.now(TAIPEI).date()


def now_taipei() -> datetime:
    return datetime.now(TAIPEI)


def _mk(y: int, m: int, d: int) -> date | None:
    if y < 1911:  # 民國年
        y += 1911
    try:
        return date(y, m, d)
    except ValueError:
        return None


# 年可以是民國（2~3 位）或西元（4 位）；分隔可為 年月日、/、.、-
_FULL = re.compile(
    r"(?P<y>\d{2,4})\s*(?:年|/|\.|-)\s*(?P<m>\d{1,2})\s*(?:月|/|\.|-)\s*(?P<d>\d{1,2})\s*日?"
)
# 同一年內的「至 4 月 28 日」這種省略年份寫法
_MD = re.compile(r"(?<!\d)(?P<m>\d{1,2})\s*月\s*(?P<d>\d{1,2})\s*日")


def parse_date(text: str) -> date | None:
    """解析單一日期字串（第一個出現的完整日期）。"""
    m = _FULL.search(text or "")
    if not m:
        return None
    return _mk(int(m["y"]), int(m["m"]), int(m["d"]))


def find_dates(text: str) -> list[tuple[int, date]]:
    """找出文字中所有日期（含省略年份者，沿用前一個年份）。回傳 (位置, 日期)。"""
    return [(a, dd) for a, _, dd in find_date_spans(text)]


def find_date_spans(text: str) -> list[tuple[int, int, date]]:
    """同 find_dates，但回傳 (起點, 終點, 日期)。"""
    out: list[tuple[int, int, date]] = []
    taken: list[tuple[int, int]] = []
    last_year = None
    for m in _FULL.finditer(text or ""):
        d = _mk(int(m["y"]), int(m["m"]), int(m["d"]))
        if d:
            out.append((m.start(), m.end(), d))
            taken.append((m.start(), m.end()))
    if out:
        out.sort()
    # 省略年份：只在前面有完整日期時補上
    for m in _MD.finditer(text or ""):
        if any(a <= m.start() < b for a, b in taken):
            continue
        prev = [d for pos, _, d in out if pos < m.start()]
        if not prev:
            continue
        last_year = prev[-1].year
        d = _mk(last_year, int(m["m"]), int(m["d"]))
        if d:
            out.append((m.start(), m.end(), d))
    out.sort()
    return out


def roc_label(d: date) -> str:
    return f"{d.year - 1911}-{d.month:02d}-{d.day:02d}"
