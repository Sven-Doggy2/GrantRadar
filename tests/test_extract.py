from datetime import date

from conftest import FIX
from radar import extract
from radar.dates import find_dates, parse_date


def conds(r):
    return {c["type"]: c for c in r["conditions"]}


def test_dates_roc_and_ad():
    assert parse_date("115年3月20日") == date(2026, 3, 20)
    assert parse_date("2026/11/30 中午") == date(2026, 11, 30)
    assert parse_date("114-05-02") == date(2025, 5, 2)
    ds = [d for _, d in find_dates("116 年 4 月 10 日至 4 月 28 日")]
    assert ds == [date(2027, 4, 10), date(2027, 4, 28)]


def test_taipei_exchange_plan_real_text():
    t = (FIX / "taipei_115_plan.txt").read_text("utf-8")
    r = extract.extract_all(t, date(2025, 10, 14), "臺北市")
    c = conds(r)
    assert c["level"]["value"] == ["jh9", "sh1", "sh2"]
    assert c["city"]["value"] == ["臺北市"]
    assert c["birth"]["value"] == {"from": "2008-03-01", "to": "2011-08-31"}
    assert c["channel"]["value"] == "school"
    assert "economic" in c and "language" in c
    assert r["deadline"]["deadline"] == date(2025, 12, 1)
    assert r["deadline"]["school_deadline"] == date(2025, 11, 17)


def test_moe_poland_real_text():
    t = (FIX / "moe_poland_115.txt").read_text("utf-8")
    r = extract.extract_all(t, date(2026, 1, 23))
    c = conds(r)
    # 具學士學位；簡章允許應屆畢業生 → 大學生也要列入
    assert set(c["level"]["value"]) >= {"grad", "master", "univ4"}
    assert c["level"]["maybe_values"] == ["univ"]
    assert c["city"]["value"] is None
    assert c["channel"]["value"] == "school"
    assert r["deadline"]["deadline"] == date(2026, 3, 20)
    assert "degree" in extract.classify_purpose("教育部辦理115年波蘭政府獎學金甄選簡章", t[:400])


def test_no_section_means_unparsed_not_excluded():
    r = extract.extract_all("本獎學金歡迎大家申請，詳見附件。", date(2026, 1, 1))
    c = conds(r)
    assert c["level"]["parsed"] is False and c["age"]["parsed"] is False


def test_age_patterns():
    sec = "申請資格：年滿15歲至未滿18歲之青年"
    a = extract.extract_age(sec)
    assert a["value"] == {"min": 15, "max": 18, "max_inclusive": False}
    a = extract.extract_age("申請資格：未滿35歲之大學生")
    assert a["value"] == {"min": None, "max": 35, "max_inclusive": False}


def test_deadline_qc_rejects_far_dates():
    r = extract.extract_deadline("報名截止日期：118年1月1日", date(2026, 1, 1))
    assert r["deadline"] is None and r["rule"] == "qc_out_of_range"


def test_scholarship_range():
    r = extract.extract_deadline(
        "●115年留學獎學金甄試報名自臺灣時間115年1月16日(五)上午8:30起至115年2月13日(五)中午12:00截止。", date(2025, 12, 29))
    assert r["opens"] == date(2026, 1, 16) and r["deadline"] == date(2026, 2, 13)


def test_compatibility_ideographs():
    # 教育部網站實際出現的相容表意字：U+F98E「年」、U+F91F「蘭」、U+F90A「金」
    t = "申請資格：大學生。報名截止：115\uf98e3月20日前函送報名資料至本部。"
    r = extract.extract_all(t, date(2026, 1, 23))
    assert r["deadline"]["deadline"] == date(2026, 3, 20)


def test_age_example_is_not_a_condition():
    a = extract.extract_age("申請資格：碩博士生，通常有年齡限制（如30歲以下）。")
    assert a["value"] is None


# ---------- 不誤篩：「為佳／亦可／不在此限」與身分、縣市 ----------
CZECH = (
    "七、申請資格\n(一) 具中華民國國籍。\n"
    "(三) 須為我國大專校院在學生,即將於 115 年取得學士學位或同等學歷者為佳,現為大學二年級及三年級生亦可提出申請。\n"
    "(四) 經就讀學校向本部推薦,未經推薦程序之個別申請案,不予受理。\n八、甄選方式"
)


def test_prefer_and_also_are_not_hard_limits():
    # 捷克短期進修：「即將取得學士為佳，大二、大三亦可」→ 大學生要列入，不能只剩學士以上
    c = extract.extract_level(extract.eligibility_section(CZECH), CZECH)
    assert "univ" in c["value"]
    assert "grad" not in c["value"]  # 「即將取得」不是已畢業
    assert "master" in c["maybe_values"]  # 大專校院在學生通常也含研究生


def test_preference_only_level_is_open():
    c = extract.extract_level("申請資格：以大學生為佳。")
    assert c["value"] == ["univ"] and c["open"] is True


def test_exception_clause_opens_level():
    c = extract.extract_level("申請資格：須為高中職學生，但經學校推薦者不在此限。")
    assert c["open"] is True


def test_age_preference_is_not_hard():
    a = extract.extract_age("申請資格：大學生，以 30 歲以下為佳。")
    assert a["parsed"] is False and a["hard"] is False
    # 同一句其他子句有「優先」不影響年齡
    a = extract.extract_age("申請資格：年滿18歲至30歲之青年，低收入戶優先錄取。")
    assert a["value"] == {"min": 18, "max": 30, "max_inclusive": True} and not a.get("open")


def test_vocational_and_graduating_levels():
    assert extract.extract_level("申請資格：五專前三年學生")["value"] == ["vc13"]
    assert extract.extract_level("申請資格：五專四、五年級學生")["value"] == ["vc45"]
    assert extract.extract_level("申請資格：五專學生")["value"] == ["vc13", "vc45"]
    assert "univ4" in extract.extract_level("申請資格：大學應屆畢業生")["value"]
    assert {"vc13", "vc45", "univ4"} <= set(extract.LEVELS)


def test_city_tai_variant_normalized():
    c = extract.extract_city("申請資格：台北市公私立高中職學校在學學生")
    assert c["value"] == ["臺北市"]
    assert extract.extract_city(None, "台南市")["value"] == ["臺南市"]
    c = extract.extract_city("申請資格：臺北市公私立學校學生優先，其他縣市學生亦可申請")
    assert c["open"] is True


def test_deadline_multi_phase_not_upcoming_and_skips_execution_date():
    text = ("一、第一階段:自公告日至116年6月30日,計畫需於活動開始日1個月前提出申請,並於116年9月30日(含當日)前執行完成。\n"
            "二、第二階段:自116年7月1日至116年11月15日,計畫需於活動開始日1個月前提出申請,並於116年12月15日(含當日)前執行完成。")
    dl = extract.extract_deadline(text)
    assert dl["deadline"] == date(2027, 11, 15)  # 不是 12/15 的執行完成日
    assert dl["opens"] is None  # 分階段受理：第一階段已開放，不標「尚未開放」
