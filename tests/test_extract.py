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
    assert set(c["level"]["value"]) >= {"grad", "master"}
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
