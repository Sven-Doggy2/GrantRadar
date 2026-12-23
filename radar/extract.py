"""規則式條件拆解（不用 LLM、不接付費 API）。

每條條件都記下：類型、運算、值、硬或軟條件、原文片段、是否判讀成功、符合的規則名稱。
判讀不出的就標 parsed=False，前端顯示「請看簡章」，而且不拿來排除申請者。
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from .dates import find_date_spans, find_dates

CITIES = [
    "臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市", "基隆市", "新竹市", "嘉義市",
    "新竹縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣",
    "臺東縣", "澎湖縣", "金門縣", "連江縣",
]

# 年級代碼：前端用同一套
LEVELS = {
    "jh7": "國中七年級", "jh8": "國中八年級", "jh9": "國中九年級",
    "sh1": "高中職一年級", "sh2": "高中職二年級", "sh3": "高中職三年級",
    "vc13": "五專一至三年級", "vc45": "五專四、五年級",
    "univ": "大學生", "univ4": "大學應屆畢業生", "master": "碩士生", "phd": "博士生", "postdoc": "博士後",
    "grad": "已畢業青年",
}
JH = ["jh7", "jh8", "jh9"]
SH = ["sh1", "sh2", "sh3"]

PURPOSES = {
    "degree": "攻讀學位", "exchange": "交換研修", "short": "短期研習／夏令營",
    "internship": "海外實習／見習", "research": "研究", "contest": "競賽或展演",
    "language": "語言進修",
}

_SECTION_HEAD = re.compile(
    r"(申請資格|甄選資格|報名資格|資格條件|申請條件|甄選對象|申請對象|招收對象|參加對象|實施對象|選送對象|補助對象|徵選對象)"
)
_FORMAL = "壹貳參叁肆伍陸柒捌玖拾"
_CN = "一二三四五六七八九十"
_ITEM_START = re.compile(rf"^\s*(?:[{_FORMAL}]+\s*、|[{_CN}]+\s*、|[（(][{_CN}\d]+[）)]|\d+\s*[\.、．]|[（(]\d+[）)])")


def _cond(ctype, op, value, hard, snippet, parsed, rule):
    return {
        "type": ctype, "op": op, "value": value, "hard": hard,
        "snippet": (snippet or "").strip()[:160], "parsed": parsed, "rule": rule,
    }


# 「為佳／優先」只是偏好；「亦可」是另外允許；「不在此限」表示有例外。
# 這些字出現時，條件不能當成很確定的硬限制。
_PREFER = re.compile(r"為佳|尤佳|較佳|為優先|優先(?:錄取|考量|推薦|選送)?")
_EXCEPT = re.compile(r"不在此限|不受此限|得不受|得放寬|酌予放寬")


def normalize_city(name: str | None) -> str | None:
    """「台」統一成「臺」，跟選單一致。"""
    return name.replace("台", "臺") if name else name


def _clauses(text: str):
    """切成子句（以，。；換行），回傳 (子句, 起點)。"""
    for m in re.finditer(r"[^，,。；;\n]+", text):
        yield m.group(0), m.start()


def _sentence_of(text: str, pos: int) -> str:
    a = max(text.rfind(ch, 0, pos) for ch in "。；\n") + 1
    ends = [i for i in (text.find(ch, pos) for ch in "。；\n") if i != -1]
    return text[a:min(ends) if ends else len(text)]


def _clause_of(text: str, pos: int) -> str:
    a = max(text.rfind(ch, 0, pos) for ch in "，,。；;\n") + 1
    ends = [i for i in (text.find(ch, pos) for ch in "，,。；;\n") if i != -1]
    return text[a:min(ends) if ends else len(text)]


def unparsed(ctype: str, note: str = "") -> dict:
    return _cond(ctype, None, None, ctype in ("level", "age", "city", "birth"), note, False, "none")


def normalize_text(text: str) -> str:
    """PDF 轉出的文字常在句子中間斷行：把不是新條目開頭的行接回上一行；拿掉（西元2008年）這類註記。"""
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[（(]\s*西元\s*\d{4}\s*年?\s*[）)]", "", text)
    lines = [ln.rstrip() for ln in text.splitlines()]
    out: list[str] = []
    for ln in lines:
        if out and ln.strip() and not _ITEM_START.match(ln) and not out[-1].endswith(("。", "：", ":")):
            out[-1] += ln.strip()
        else:
            out.append(ln)
    return "\n".join(out)


def _heading_level(line: str) -> int | None:
    t = line.strip()
    if re.match(rf"^[{_FORMAL}]+\s*、", t):
        return 1
    if re.match(rf"^[{_CN}]+\s*、", t):
        return 2
    return None


def eligibility_section(text: str) -> str | None:
    """取出所有「申請資格／對象」段落並合併；找不到就回 None（不從全文硬抓，避免誤判）。

    段落結束點：遇到同層或更上層的下一個標題（壹、/一、）。
    """
    if not text:
        return None
    lines = normalize_text(text).splitlines()
    parts: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if _SECTION_HEAD.search(ln):
            lvl = _heading_level(ln) or 3
            buf = [ln]
            j = i + 1
            while j < len(lines):
                hl = _heading_level(lines[j])
                if hl is not None and hl <= lvl and not _SECTION_HEAD.search(lines[j]):
                    break
                buf.append(lines[j])
                j += 1
                if sum(len(b) for b in buf) > 1500:
                    break
            parts.append("\n".join(buf))
            i = j
        else:
            i += 1
    return "\n".join(parts)[:3000] if parts else None


def _sentence(text: str, m: re.Match) -> str:
    """取出包含這個比對結果的整句（以。；換行分句）。"""
    a = max(text.rfind(ch, 0, m.start()) for ch in "。；\n") + 1
    ends = [i for i in (text.find(ch, m.end()) for ch in "。；\n") if i != -1]
    b = min(ends) if ends else len(text)
    return text[a:b + 1].strip()


def _snip(text: str, m: re.Match, pad: int = 25) -> str:
    return text[max(0, m.start() - pad): m.end() + pad].replace("\n", " ")


# ---------- 年級／身分 ----------
# (規則, 對應年級, 規則名稱, 可能也符合的年級)
_LEVEL_RULES: list[tuple[str, list[str], str, list[str]]] = [
    (r"國中九年級|國九|九年級", ["jh9"], "jh9", []),
    (r"國民中學|國中(?:生|學生|在學)", JH, "jh_any", []),
    (r"高(?:中|級中等學校)[職]?(?:學校)?[一1](?:、|及|至|-|~|－)?[二2](?:年級)|高一、高二|(?<!大學)(?<!五專)一、二年級", ["sh1", "sh2"], "sh12", []),
    (r"高(?:中|級中等學校)[職]?(?:學校)?[一1]年級", ["sh1"], "sh1", []),
    (r"高(?:中|級中等學校)[職]?(?:學校)?[二2]年級", ["sh2"], "sh2", []),
    (r"高中(?:職)?生|高級中等學校(?:在學)?學生|高中職(?:在學)?學生", SH, "sh_any", []),
    (r"五專(?:前三年|[一二三1-3][^，。；]{0,6}年級)", ["vc13"], "vc13", []),
    (r"五專(?:後二年|[四五45][^，。；]{0,6}年級)", ["vc45"], "vc45", []),
    (r"五專(?!前三年|後二年|[一二三四五1-5])", ["vc13", "vc45"], "vc_any", []),
    (r"大學部|學士班|大學生|大學(?:在學)?學生|大學(?:部)?[一二三四1-4][^，。；]{0,8}年級", ["univ"], "univ", []),
    # 「大專校院在學生」通常也包含研究生，研究生列為可能符合
    (r"大專(?:校院)?(?:在學)?(?:學生|生)", ["univ", "vc45"], "college_student", ["master", "phd"]),
    (r"(?:大學)?應屆畢業(?:之)?(?:大學)?生", ["univ4"], "graduating", []),
    (r"碩士班|碩士生|碩士(?:在學)?學生", ["master"], "master", []),
    (r"博士班|博士生|博士(?:在學)?學生|博士候選人", ["phd"], "phd", []),
    (r"博士後", ["postdoc"], "postdoc", []),
    # 「具學士以上學位」= 已大學畢業
    (r"(?:具|取得|已獲|獲有)(?:國內外)?(?:大學|學士)(?:以上)?學位|學士(?:以上)?學位|大學(?:以上)?畢業",
     ["grad", "master", "phd", "postdoc"], "bachelor_holder", []),
    (r"(?:具|取得|獲有)碩士(?:以上)?學位", ["grad", "phd", "postdoc"], "master_holder", []),
]
_FUTURE = re.compile(r"即將|預計|將於")


def extract_level(section: str | None, full_text: str = "") -> dict:
    if not section:
        return unparsed("level", "簡章未找到申請資格段落")
    hard: list[str] = []     # 簡章要求或明說可以的身分
    prefer: list[str] = []   # 只出現在「為佳／優先」子句的身分
    maybe: list[str] = []
    snips, rules, opened = [], [], False

    def add(lst, codes):
        for c in codes:
            if c not in lst:
                lst.append(c)

    for clause, off in _clauses(section):
        is_pref = bool(_PREFER.search(clause))
        for pat, codes, rule, mb in _LEVEL_RULES:
            m = re.search(pat, clause)
            if not m:
                continue
            if rule in ("bachelor_holder", "master_holder") and _FUTURE.search(clause[:m.start()]):
                # 「即將於 113 年取得學士學位」是應屆畢業的大學生，不是已畢業
                codes, rule = ["univ4", "univ"], "graduating_senior"
            add(prefer if is_pref else hard, codes)
            add(maybe, mb)
            snips.append(clause.strip())
            rules.append(rule + ("(偏好)" if is_pref else ""))
            if _EXCEPT.search(_sentence_of(section, off + m.start())):
                opened = True
    # 「九年級」與泛指國中同時出現時，以較精確者為準
    if "jh9" in rules and "jh_any" in rules:
        hard = [c for c in hard if c not in ("jh7", "jh8")]
    if not hard and not prefer:
        return unparsed("level", section[:120])
    if hard:
        found = hard
        add(maybe, [c for c in prefer if c not in hard])
    else:
        # 只寫了「以○○為佳／優先」：列出的身分符合，其他身分也可能可以
        found, opened = prefer, True
    c = _cond("level", "in", found, True, " / ".join(snips[:3]), True, "+".join(rules))
    # 只寫「具學士學位」但簡章其他地方允許應屆畢業生 → 應屆畢業生列入、一般大學生列為可能符合
    if "bachelor_holder" in rules and "univ" not in found and re.search(r"應屆畢業", full_text or section):
        add(found, ["univ4"])
        add(maybe, ["univ"])
        c["rule"] += "+graduating_senior"
    maybe = [x for x in maybe if x not in found]
    if maybe:
        c["maybe_values"] = maybe
    if opened:
        c["open"] = True  # 列出的不是唯一可以的身分：沒列到的人判「可能符合」，不判不符合
    return c


# ---------- 年齡 ----------
_AGE_PATTERNS = [
    # 15 歲至未滿 18 歲、15至30歲、15-30歲
    (r"(\d{1,2})\s*歲?\s*(?:至|到|~|～|-|－)\s*未滿\s*(\d{1,2})\s*歲", "range_lt"),
    (r"(\d{1,2})\s*(?:歲)?\s*(?:至|到|~|～|-|－)\s*(\d{1,2})\s*歲", "range"),
    (r"未滿\s*(\d{1,2})\s*(?:足)?歲", "lt"),
    (r"(\d{1,2})\s*(?:足)?歲以下", "le"),
    (r"(?:年滿|(?<!未)滿)\s*(\d{1,2})\s*(?:足)?歲(?:以上)?", "ge"),
    (r"(\d{1,2})\s*(?:足)?歲以上", "ge"),
]


def extract_age(section: str | None) -> dict:
    if not section:
        return unparsed("age", "簡章未找到申請資格段落")
    lo, hi, hi_inc, snips, rules = None, None, True, [], []
    pref_snips, opened = [], False
    for pat, kind in _AGE_PATTERNS:
        for m in re.finditer(pat, section):
            if re.search(r"(?:如|例如|通常|一般|約)\s*$", section[max(0, m.start() - 6):m.start()]):
                continue  # 「通常有年齡限制（如30歲以下）」只是舉例，不當條件
            sent = _sentence_of(section, m.start())
            if _PREFER.search(_clause_of(section, m.start())):
                pref_snips.append(_snip(section, m, 15))
                continue  # 「以 35 歲以下為佳」不是硬限制
            if _EXCEPT.search(sent):
                opened = True
            a = int(m.group(1))
            if kind in ("range", "range_lt"):
                b = int(m.group(2))
                if not (0 < a < b <= 99):
                    continue
                lo = a if lo is None else min(lo, a)
                hi, hi_inc = b, kind == "range"
            elif kind == "lt":
                if hi is None:
                    hi, hi_inc = a, False
            elif kind == "le":
                if hi is None:
                    hi, hi_inc = a, True
            elif kind == "ge":
                if lo is None:
                    lo = a
            snips.append(_snip(section, m, 15))
            rules.append(kind)
        if hi is not None and lo is not None:
            break
    if lo is None and hi is None:
        if pref_snips:  # 只有「為佳」的年齡：讀得到但不是硬限制，請看簡章
            return _cond("age", None, None, False, " / ".join(pref_snips[:2]), False, "age_preference")
        # 沒寫年齡不代表有問題，也不代表沒限制
        return _cond("age", None, None, False, "簡章資格段未寫年齡限制", True, "no_age_limit")
    if lo is not None and hi is not None and lo > hi:
        return unparsed("age", " / ".join(snips))
    c = _cond("age", "range", {"min": lo, "max": hi, "max_inclusive": hi_inc}, True,
              " / ".join(snips[:2]), True, "+".join(rules))
    if opened:
        c["open"] = True
    return c


# ---------- 縣市 ----------
def extract_city(section: str | None, default_city: str | None = None) -> dict:
    default_city = normalize_city(default_city)
    if section:
        section = normalize_city(section)  # 簡章常寫「台北市」，統一成「臺北市」再比
        hits = []
        for c in CITIES:
            m = re.search(rf"{c}(?:政府)?(?:所屬|轄屬|轄內|公私立|市立|縣立|立案)?[^，。；\n]{{0,12}}學校", section)
            if m:
                hits.append((c, m))
        # 「設籍」也算
        for c in CITIES:
            m = re.search(rf"設籍(?:於)?{c}", section)
            if m and c not in [h[0] for h in hits]:
                hits.append((c, m))
        if hits:
            c = _cond("city", "in", [h[0] for h in hits], True, _snip(section, hits[0][1]), True, "city_school")
            if any(_PREFER.search(_clause_of(section, m.start())) or _EXCEPT.search(_sentence_of(section, m.start()))
                   for _, m in hits):
                c["open"] = True  # 「本市學生優先」「外縣市不在此限」：外縣市的人也可能可以
            return c
        m = re.search(r"本[市縣][^，。；\n]{0,20}(?:學校|學籍|國民中學|高級中等)", section)
        if m and default_city:
            c = _cond("city", "in", [default_city], True, _snip(section, m), True, "this_city")
            if _PREFER.search(_clause_of(section, m.start())) or _EXCEPT.search(_sentence_of(section, m.start())):
                c["open"] = True
            return c
    if default_city:
        return _cond("city", "in", [default_city], True,
                     f"{default_city}政府教育局辦理之計畫（依來源判定）", True, "source_default")
    return _cond("city", None, None, False, "未限定縣市", True, "no_city_limit")


# ---------- 申請管道 ----------
_SCHOOL_CHANNEL = re.compile(
    r"經(?:所屬|就讀|原|各)?(?:學校|校方)[^，。]{0,6}(?:推薦|薦送|選送|報名|同意)|由(?:所屬|就讀|各)?學校(?:推薦|薦送|統一|彙整|選送)|學校推薦|學校薦送|向(?:所屬|就讀)?學校(?:提出)?申請"
)


def extract_channel(text: str | None) -> dict:
    if not text:
        return unparsed("channel")
    m = _SCHOOL_CHANNEL.search(text)
    if m:
        return _cond("channel", "eq", "school", False, _snip(text, m), True, "school_channel")
    return _cond("channel", "eq", "self", False, "簡章未提到須經學校", True, "default_self")


# ---------- 截止日 ----------
_DL_KEY = re.compile(r"報名|申請|收件|送達|截止|受理|提出|繳交|寄達|上傳|送件|函送")
_DL_NEG = re.compile(r"面試|口試|筆試|公告(?!日|之日)|放榜|出國|錄取|研習期間|活動期間|核定|啟程|簽訂|契約|撥款|返國|成果|複查|審查結果|補件|補正|入學許可|受獎資格|候選人|說明會|遞補|放棄")


_DONE_AFTER = re.compile(r"[^。，,]{0,6}?(?:執行|完成|結束|辦理完畢|核銷)")


def _sentences(text: str):
    for m in re.finditer(r"[^。；\n]+", text):
        yield m.group(0), m.start()


def extract_deadline(text: str | None, published: date | None = None) -> dict:
    """從全文找「報名／申請截止日」。

    規則：只看含報名類關鍵字、且不含面試／公告等字眼的句子；
    同一句有區間時，前者是開放日、後者是截止日；多個候選取最晚者（經學校申請時，
    校內截止較早、官方截止較晚，卡片另外提示校內期限）。
    """
    if not text:
        return {"deadline": None, "opens": None, "parsed": False, "snippet": "", "rule": "none"}
    text = unicodedata.normalize("NFKC", text)
    cands, opens = [], []
    for s, _ in _sentences(text):
        if not _DL_KEY.search(s) or _DL_NEG.search(s):
            continue
        # 「於某日前執行完成」這類是活動或核銷期限，不是報名截止日
        spans = [sp for sp in find_date_spans(s) if not _DONE_AFTER.match(s[sp[1]:sp[1] + 12])]
        if not spans:
            continue
        # 明確的區間「A（起）至 B」：A 是開放日
        for (a0, a1, da), (b0, _, db) in zip(spans, spans[1:]):
            gap = s[a1:b0]
            if len(gap) <= 16 and re.search(r"至|到|~|～|－|—", gap) and da <= db:
                opens.append(da)
        cands.append((spans[-1][2], s))
    if not cands:
        return {"deadline": None, "opens": None, "parsed": False, "snippet": "", "rule": "no_candidate"}
    dl, snip = max(cands, key=lambda x: x[0])
    op = min(opens) if opens else None
    # 分階段受理（各階段截止日不同）時，第一個「起」日期常是後面階段的開放日；
    # 寧可標開放中，不要誤標「尚未開放」
    if len({d for d, _ in cands}) > 1:
        op = None
    # 學生向學校申請的期限（校內截止日，通常比官方早）
    school = [dd for dd, s in cands if re.search(r"向(?:所屬|就讀|推薦)?學校(?:提出)?申請", s) and dd < dl]
    school_dl = min(school) if school else None
    # 品質檢查：截止日要在公告日之後、一年之內
    if published and not (published <= dl <= published.replace(year=published.year + 1)):
        return {"deadline": None, "opens": None, "parsed": False, "snippet": snip.strip()[:160],
                "rule": "qc_out_of_range"}
    if op and op > dl:
        op = None
    return {"deadline": dl, "opens": op, "school_deadline": school_dl, "parsed": True,
            "snippet": snip.strip()[:160], "rule": "keyword_sentence"}


# ---------- 出生日期區間 ----------
_BIRTH = re.compile(
    r"(?P<a>(?:民國)?\s*\d{2,4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)[^，。]{0,8}?以後[^，。]{0,6}?"
    r"(?P<b>(?:民國)?\s*\d{2,4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)[^，。]{0,8}?以前出生"
    r"|(?P<c>(?:民國)?\s*\d{2,4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)[^，。]{0,8}?(?P<dir>以後|之後|以前|之前)出生"
)


def extract_birth(section: str | None) -> dict | None:
    if not section:
        return None
    from .dates import parse_date
    m = _BIRTH.search(section)
    if not m:
        return None
    if m.group("a"):
        lo, hi = parse_date(re.sub(r"民國|\s", "", m.group("a"))), parse_date(re.sub(r"民國|\s", "", m.group("b")))
    else:
        x = parse_date(re.sub(r"民國|\s", "", m.group("c")))
        lo, hi = (x, None) if m.group("dir") in ("以後", "之後") else (None, x)
    if not lo and not hi:
        return unparsed("birth", _snip(section, m))
    return _cond("birth", "range", {"from": lo.isoformat() if lo else None, "to": hi.isoformat() if hi else None},
                 True, _snip(section, m, 10), True, "birth_range")


# ---------- 經濟條件（軟條件，只標示） ----------
def extract_economic(text: str | None) -> dict | None:
    if not text:
        return None
    m = re.search(r"低收入戶|中低收入戶|經濟弱勢|經濟不利|家庭年所得|所得級距|綜合所得稅|助力方案", text)
    if not m:
        return None
    return _cond("economic", "note", "依家庭經濟條件有不同補助或名額", False, _snip(text, m), True, "economic_keyword")


# ---------- 語言門檻（軟條件，第一階段只顯示原文） ----------
def extract_language(section: str | None) -> dict | None:
    if not section:
        return None
    m = re.search(r"TOEFL|IELTS|托福|雅思|全民英檢|GEPT|多益|TOEIC|JLPT|日本語能力|TOPIK|韓國語能力|CEFR|[ABC][12]\s*(?:級|等級|以上)", section)
    if not m:
        return None
    return _cond("language", "note", "有語言能力門檻", False, _sentence(section, m), True, "language_keyword")


# ---------- 目的 ----------
_PURPOSE_RULES = [
    (r"攻讀|學位|留學獎學金|公費留學", "degree"),
    (r"交換|研修|一學年|出國一年|海外留學", "exchange"),
    (r"夏令營|冬令營|研習營|短期研習|研習團|參訪|見學|營隊", "short"),
    (r"實習|見習|蹲點|培訓", "internship"),
    (r"研究|進修研究|博士後", "research"),
    (r"競賽|比賽|展演|藝術節", "contest"),
    (r"語文|語言|韓語|日語|華語|斯拉夫語|波蘭語", "language"),
]


def classify_purpose(title: str, extra: str = "") -> list[str]:
    s = f"{title} {extra}"
    out = []
    for pat, code in _PURPOSE_RULES:
        if re.search(pat, s) and code not in out:
            out.append(code)
    return out


def extract_all(text: str | None, published: date | None = None, default_city: str | None = None) -> dict:
    """從一份簡章（純文字）拆出所有條件。"""
    text = normalize_text(text or "")
    sec = eligibility_section(text)
    conds = [extract_level(sec, text), extract_age(sec), extract_city(sec, default_city), extract_channel(text)]
    for extra in (extract_birth(sec), extract_economic(text), extract_language(sec)):
        if extra:
            conds.append(extra)
    dl = extract_deadline(text, published)
    return {"conditions": conds, "deadline": dl, "section_found": bool(sec)}
