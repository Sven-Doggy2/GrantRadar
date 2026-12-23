"""每日流程：抓列表 → 抓簡章 → 拆條件 → 品質檢查 → 變更偵測 → 狀態 → 三年刪除 → 連結檢查 → 輸出。

用法：python -m radar.pipeline [--no-links] [--sources moe_foreign_gov,taipei_doe]
有來源異常（抓到 0 筆、解析失敗）時，該來源當天不更新、舊資料不動，最後以非 0 結束，
GitHub Actions 會寄信通知程式庫擁有者。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import traceback
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import extract, fetch, location
from .dates import now_taipei, today_taipei

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
RETENTION_YEARS = 3
CLOSING_DAYS = 14
UNSEEN_DAYS = 60
LINK_FAILS = 3


# ---------- 存取 ----------
def load(name, default):
    p = DATA / name
    return json.loads(p.read_text("utf-8")) if p.exists() else default


def save(name, obj):
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n", "utf-8")


def d(s) -> date | None:
    if s is None or isinstance(s, date):
        return s
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def iso(x):
    return x.isoformat() if isinstance(x, date) else x


# ---------- 計畫與梯次 ----------
_YEAR = re.compile(r"(?:\d{4}|\d{2,3})\s*(?:學年度|年度|年)|20\d\d[-–]\d{2,4}")


def program_key(title: str) -> str:
    t = _YEAR.sub("", title)
    t = re.sub(r"教育部(辦理)?|甄選簡章|簡章|開放申請|\s|[()（）/]", "", t)
    return t or title


def round_id(item: dict) -> str:
    key = f"{item['source']}|{item['title']}|{item.get('code') or item.get('pdf_url') or item['url']}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def title_year_past(title: str, today: date) -> bool:
    """標題寫的年度（民國或西元）早於今年 → 一定是舊梯次。"""
    roc_now = today.year - 1911
    for m in re.finditer(r"(?<!\d)(\d{3})\s*(?:學年度|年度|年)", title):
        y = int(m.group(1))
        if 100 <= y < roc_now:
            return True
    for m in re.finditer(r"(?<!\d)(20\d\d)\s*年", title):
        if int(m.group(1)) < today.year:
            return True
    return False


def compute_status(r: dict, today: date) -> str:
    dl, op = d(r.get("deadline")), d(r.get("opens"))
    if dl:
        if today > dl:
            return "closed"
        if op and today < op:
            return "upcoming"
        return "closing" if (dl - today).days <= CLOSING_DAYS else "open"
    # 沒有明確截止日
    if title_year_past(r["title"], today):
        return "closed"
    pub, seen = d(r.get("published")), d(r.get("last_seen"))
    if pub and (today - pub).days > 365:
        return "closed"
    if seen and (today - seen).days > UNSEEN_DAYS:
        return "closed"
    return "rolling"


def expired_for_retention(r: dict, today: date) -> bool:
    ref = d(r.get("deadline")) or d(r.get("published")) or d(r.get("first_seen"))
    if not ref:
        return False
    try:
        limit = ref.replace(year=ref.year + RETENTION_YEARS)
    except ValueError:  # 2/29
        limit = ref + timedelta(days=365 * RETENTION_YEARS + 1)
    return today > limit


def build_conditions(item: dict, ex: dict | None) -> list[dict]:
    fixed = item.get("fixed_conditions") or []
    covered = set()
    for c in fixed:
        covered.add(c["type"])
        if c["type"] == "any":
            covered |= {x["type"] for x in c["items"]}
    out = list(fixed)
    if ex:
        out += [c for c in ex["conditions"] if c["type"] not in covered]
    else:
        for t in ("level", "age", "city"):
            if t not in covered:
                if t == "city":
                    out.append(extract.extract_city(None, item.get("default_city")))
                else:
                    out.append(extract.unparsed(t, "各國彙整資料，請看簡章" if item.get("compilation") else "簡章內容無法讀取"))
    if item.get("channel"):
        # 來源設定的申請管道（例如只能經學校申請）優先於簡章文字的推斷
        out = [c for c in out if c["type"] != "channel"]
        out.append(extract._cond("channel", "eq", item["channel"], False, "", True, "source_fixed"))
    # 縣市名稱「台」統一成「臺」，跟網頁選單一致
    for c in out:
        for x in (c["items"] if c["type"] == "any" else [c]):
            if x["type"] == "city" and isinstance(x.get("value"), list):
                x["value"] = [extract.normalize_city(v) for v in x["value"]]
    return out


def enrich(item: dict, today: date, get_pdf_text=fetch.pdf_text) -> dict:
    """抓簡章、拆條件，回傳一筆梯次資料（不含狀態）。"""
    text, pdf_err, final_pdf = item.get("text") or "", None, item.get("pdf_url")
    need_pdf = item.get("pdf_url") and item.get("kind") != "yda"
    if need_pdf:
        try:
            ptxt, final_pdf = get_pdf_text(item["pdf_url"])
            text = f"{text}\n{ptxt}" if text else ptxt
        except Exception as e:  # 簡章讀不到：條件全部標未判讀，不排除
            pdf_err = str(e)[:200]
    pub = item.get("published")
    item["title"] = extract.normalize_text(item["title"]).strip()
    # 各國彙整 PDF 一份含多項獎學金、版面是大表格，規則讀出來的條件不可靠 → 全部標「請看簡章」
    ex = None if item.get("compilation") else (
        extract.extract_all(text, pub, item.get("default_city")) if text.strip() else None)
    dl = {"deadline": item.get("deadline"), "opens": item.get("opens"), "parsed": bool(item.get("deadline")),
          "snippet": item.get("deadline_text", ""), "rule": "source_field"}
    if not item.get("deadline") and ex:
        dl = ex["deadline"]
    if item.get("compilation"):
        dl["snippet"] = "各國獎學金彙整資料，截止日請看簡章"
    purpose = item.get("purpose") or extract.classify_purpose(item["title"], text[:400])
    r = {
        "id": round_id(item),
        "source": item["source"],
        "organizer": item.get("organizer", ""),
        "program_id": hashlib.sha1(program_key(item.get("program_title") or item["title"]).encode()).hexdigest()[:10],
        "program_title": item.get("program_title") or program_key(item["title"]),
        "title": item["title"],
        "published": iso(pub),
        "opens": iso(dl.get("opens")),
        "deadline": iso(dl.get("deadline")),
        "school_deadline": iso(dl.get("school_deadline")),
        "deadline_parsed": dl.get("parsed", False),
        "deadline_snippet": (dl.get("snippet") or "")[:160],
        "deadline_note": item.get("deadline_note", ""),
        "url": item["url"],
        "detail_url": item.get("detail_url"),
        "pdf_url": final_pdf if final_pdf and str(final_pdf).lower().endswith(".pdf") else item.get("pdf_url"),
        "pdf_error": pdf_err,
        "purpose": purpose,
        "conditions": build_conditions(item, ex),
        "content_hash": hashlib.sha1(text.encode()).hexdigest()[:16] if text else None,
    }
    for k in ("country", "city_abroad", "period", "quota", "summary", "category", "topic", "code"):
        if item.get(k):
            r[k] = item[k]
    if item.get("period_start"):
        r["period_start"] = iso(item["period_start"])
    ch = next((c for c in r["conditions"] if c["type"] == "channel"), None)
    r["channel"] = ch["value"] if ch and ch.get("parsed") else None
    return r


def qc(r: dict) -> list[str]:
    """自動品質檢查：不合理的值改標未判讀（不拿來排除申請者）。"""
    problems = []
    for c in r["conditions"]:
        items = c["items"] if c["type"] == "any" else [c]
        for x in items:
            if x["type"] == "age" and x.get("parsed") and x.get("value"):
                lo, hi = x["value"].get("min"), x["value"].get("max")
                if (lo is not None and not 5 <= lo <= 60) or (hi is not None and not 5 <= hi <= 70) or (
                        lo is not None and hi is not None and lo > hi):
                    x.update(parsed=False, rule="qc_age")
                    problems.append("age")
    pub, dl = d(r.get("published")), d(r.get("deadline"))
    if pub and dl and not (pub - timedelta(days=7) <= dl <= pub + timedelta(days=400)):
        r["deadline"], r["deadline_parsed"] = None, False
        problems.append("deadline")
    return problems


# ---------- 連結檢查 ----------
def check_links(rounds: dict, links: dict, today: date, status_fn=fetch.status) -> None:
    weekly = today.weekday() == 0
    todo = set()
    for r in rounds.values():
        if r["status"] != "closed" or weekly:
            todo |= {r.get("pdf_url"), r.get("url")} - {None}
    for url in sorted(todo):  # 每個網址每天只查一次
        st = status_fn(url)
        rec = links.setdefault(url, {"fails": 0})
        rec.update(last_checked=today.isoformat(), http=st)
        rec["fails"] = 0 if 200 <= st < 400 else rec.get("fails", 0) + 1
    for r in rounds.values():
        r["link_broken"] = any(links.get(u, {}).get("fails", 0) >= LINK_FAILS for u in (r.get("url"), r.get("pdf_url")) if u)


# ---------- 主流程 ----------
def run(sources: list[dict], collect_fn, today: date | None = None, get_pdf_text=fetch.pdf_text,
        do_links=True, status_fn=fetch.status) -> dict:
    today = today or today_taipei()
    rounds: dict = load("rounds.json", {})
    changes: list = load("change_log.json", [])
    links: dict = load("link_check.json", {})
    state: dict = load("sources_state.json", {})
    report = {"date": today.isoformat(), "sources": {}, "new": [], "changed": [], "deleted": 0, "anomalies": []}

    for src in sources:
        if not src.get("enabled", True):
            continue
        sid = src["id"]
        prev = state.get(sid, {})
        msg = None
        try:
            items, raw = collect_fn(src)
        except Exception as e:
            msg = f"{sid}: 抓取失敗 {e}"
            traceback.print_exc()
        else:
            if raw == 0:
                msg = f"{sid}: 列表抓到 0 筆，可能改版，今天不更新此來源"
        if msg:
            # tolerate：連續失敗幾天才通知（各單位網站偶爾連不上，不必每次都寄信）
            streak = prev.get("fail_streak", 0) + 1
            if streak >= src.get("tolerate", 1):
                report["anomalies"].append(msg)
            state[sid] = {**prev, "last_error": msg, "last_error_at": today.isoformat(), "fail_streak": streak}
            continue
        n_new = n_chg = 0
        parsed_stats = {"items": len(items), "level": 0, "age": 0, "city": 0, "deadline": 0}
        for it in items:
            rid = round_id(it)
            old = rounds.get(rid)
            if old and d(old.get("deadline")) and expired_for_retention(old, today):
                continue
            # 已收錄且已截止的舊梯次不必天天重抓簡章
            # 單一計畫頁每年在同一頁更新，截止後仍要每天重讀
            if old and old.get("status") == "closed" and old.get("content_hash") and it.get("kind") != "page":
                old["last_seen"] = today.isoformat()
                continue
            r = enrich(it, today, get_pdf_text)
            qc(r)
            r["first_seen"] = old["first_seen"] if old else today.isoformat()
            r["last_seen"] = today.isoformat()
            r["last_checked"] = today.isoformat()
            if old:
                for f in ("deadline", "opens", "content_hash", "pdf_url"):
                    if old.get(f) != r.get(f) and old.get(f) is not None:
                        changes.append({"round": rid, "title": r["title"], "field": f, "old": old.get(f),
                                        "new": r.get(f), "detected": today.isoformat()})
                        if f == "deadline" and r.get("deadline") and old.get("deadline") and r["deadline"] > old["deadline"]:
                            r["extended_from"] = old["deadline"]
                        n_chg += 1
                if old.get("extended_from") and not r.get("extended_from"):
                    r["extended_from"] = old["extended_from"]
                if old.get("link_broken"):
                    r["link_broken"] = old["link_broken"]
            else:
                report["new"].append(r["title"])
                n_new += 1
            rounds[rid] = r
            for c in r["conditions"]:
                for x in (c["items"] if c["type"] == "any" else [c]):
                    if x["type"] in ("level", "age", "city") and x.get("parsed"):
                        parsed_stats[x["type"]] += 1
            if r.get("deadline"):
                parsed_stats["deadline"] += 1
        if n_chg:
            report["changed"].append(f"{sid}: {n_chg} 項變更")
        state[sid] = {"last_success": today.isoformat(), "raw_count": raw, "items": len(items), "fail_streak": 0,
                      "new": n_new, "changed": n_chg, "last_error": prev.get("last_error"),
                      "last_error_at": prev.get("last_error_at")}
        report["sources"][sid] = parsed_stats

    # 補助地點：每次依目前規則重算（含已截止、不再重抓簡章的舊梯次）
    location.apply(rounds, sources)

    # 狀態與三年保留
    for rid in list(rounds):
        r = rounds[rid]
        if expired_for_retention(r, today):
            del rounds[rid]
            report["deleted"] += 1
            continue
        r["status"] = compute_status(r, today)
    keep = set(rounds)
    changes = [c for c in changes if c["round"] in keep]
    for url in list(links):
        if not any(url in (r.get("url"), r.get("pdf_url")) for r in rounds.values()):
            del links[url]

    if do_links:
        check_links(rounds, links, today, status_fn)

    save("rounds.json", rounds)
    save("change_log.json", changes)
    save("link_check.json", links)
    save("sources_state.json", state)
    write_site(rounds, changes, state, report, today)
    return report


def write_site(rounds, changes, state, report, today):
    SITE.mkdir(parents=True, exist_ok=True)
    public = []
    for r in rounds.values():
        x = {k: v for k, v in r.items() if k not in ("content_hash", "pdf_error")}
        x["changes"] = [c for c in changes if c["round"] == r["id"] and c["field"] == "deadline"]
        public.append(x)
    public.sort(key=lambda r: (r["status"] == "closed", r.get("deadline") or "9999"))
    out = {
        "generated_at": now_taipei().isoformat(timespec="minutes"),
        "today": today.isoformat(),
        "rounds": public,
        "today_changes": {"new": report["new"], "changed": report["changed"]},
        "sources": {k: {"last_success": v.get("last_success"), "items": v.get("items")} for k, v in state.items()},
        "labels": {"levels": extract.LEVELS, "purposes": extract.PURPOSES, "cities": extract.CITIES,
                   **location.labels()},
    }
    (SITE / "data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), default=str), "utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-links", action="store_true", help="略過連結檢查")
    ap.add_argument("--sources", help="只跑這些來源 id（逗號分隔）")
    a = ap.parse_args(argv)
    from .collect import collect

    srcs = yaml.safe_load((ROOT / "sources.yaml").read_text("utf-8"))["sources"]
    if a.sources:
        want = set(a.sources.split(","))
        srcs = [s for s in srcs if s["id"] in want]
    rep = run(srcs, collect, do_links=not a.no_links)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if rep["anomalies"]:
        print("有來源異常，請查看上面的 anomalies。", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
