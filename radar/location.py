"""補助地點：從來源欄位、來源設定與標題讀出補助限定的國家或區域（規則式，不用 LLM）。

結果存成一條 type="location" 的條件：
- value：地點清單（國家或區域名稱，例如 ["日本"]、["歐洲"]）；parsed=True
- any=True：來源設定確定不限地點
- schools=True：只限指定學校或課程（學生無法選，只顯示提示，不拿來比對）
- 讀不出來：parsed=False，前端顯示「請看簡章」；學生有選地點時算「可能符合」，不判不符合
"""
from __future__ import annotations

import re

# 區域 → 國家。一個國家可以屬於多個區域（例如土耳其同時算亞洲與歐洲）。
REGIONS: dict[str, list[str]] = {
    "亞洲": ["日本", "韓國", "蒙古", "香港", "澳門", "新加坡", "馬來西亞", "泰國", "越南", "印尼", "菲律賓", "汶萊",
             "柬埔寨", "寮國", "緬甸", "印度", "尼泊爾", "不丹", "孟加拉", "斯里蘭卡", "巴基斯坦", "以色列", "約旦",
             "阿拉伯聯合大公國", "沙烏地阿拉伯", "卡達", "土耳其", "哈薩克", "烏茲別克"],
    "東南亞": ["新加坡", "馬來西亞", "泰國", "越南", "印尼", "菲律賓", "汶萊", "柬埔寨", "寮國", "緬甸"],
    "歐洲": ["英國", "愛爾蘭", "法國", "德國", "荷蘭", "比利時", "盧森堡", "瑞士", "奧地利", "義大利", "西班牙", "葡萄牙",
             "希臘", "瑞典", "挪威", "丹麥", "芬蘭", "冰島", "波蘭", "捷克", "斯洛伐克", "匈牙利", "斯洛維尼亞",
             "克羅埃西亞", "羅馬尼亞", "保加利亞", "立陶宛", "拉脫維亞", "愛沙尼亞", "烏克蘭", "摩納哥", "馬爾他",
             "賽普勒斯", "塞爾維亞", "土耳其", "梵蒂岡"],
    "歐盟": ["法國", "德國", "荷蘭", "比利時", "盧森堡", "奧地利", "義大利", "西班牙", "葡萄牙", "希臘", "瑞典", "丹麥",
             "芬蘭", "波蘭", "捷克", "斯洛伐克", "匈牙利", "斯洛維尼亞", "克羅埃西亞", "羅馬尼亞", "保加利亞", "立陶宛",
             "拉脫維亞", "愛沙尼亞", "愛爾蘭", "馬爾他", "賽普勒斯"],
    "北美洲": ["美國", "加拿大"],
    "中南美洲": ["墨西哥", "貝里斯", "瓜地馬拉", "宏都拉斯", "薩爾瓦多", "尼加拉瓜", "哥斯大黎加", "巴拿馬", "海地",
                 "多明尼加", "聖克里斯多福及尼維斯", "聖露西亞", "聖文森", "巴拉圭", "巴西", "阿根廷", "智利", "秘魯",
                 "哥倫比亞", "厄瓜多"],
    "大洋洲": ["澳洲", "紐西蘭", "帛琉", "斐濟", "馬紹爾群島", "吐瓦魯", "諾魯", "巴布亞紐幾內亞", "所羅門群島", "吉里巴斯"],
    "非洲": ["南非", "史瓦帝尼", "埃及", "肯亞", "摩洛哥", "索馬利蘭", "奈及利亞", "迦納", "衣索比亞"],
}
REGIONS["美洲"] = REGIONS["北美洲"] + REGIONS["中南美洲"]
REGION_ORDER = ["亞洲", "東南亞", "歐洲", "歐盟", "北美洲", "中南美洲", "美洲", "大洋洲", "非洲"]

COUNTRIES = sorted({c for v in REGIONS.values() for c in v})

# 別名（含城市、英文）→ 標準名稱
ALIASES = {
    "澳大利亞": "澳洲", "南韓": "韓國", "大韓民國": "韓國", "英倫": "英國", "英格蘭": "英國", "蘇格蘭": "英國",
    "意大利": "義大利", "星國": "新加坡", "拉丁美洲": "中南美洲", "中美洲": "中南美洲", "南美洲": "中南美洲",
    "東京": "日本", "大阪": "日本", "京都": "日本", "福岡": "日本", "沖繩": "日本", "札幌": "日本",
    "首爾": "韓國", "釜山": "韓國",
    "紐約": "美國", "芝加哥": "美國", "休士頓": "美國", "洛杉磯": "美國", "舊金山": "美國", "波士頓": "美國",
    "華盛頓": "美國", "西雅圖": "美國", "夏威夷": "美國", "矽谷": "美國", "亞特蘭大": "美國", "邁阿密": "美國",
    "溫哥華": "加拿大", "多倫多": "加拿大", "渥太華": "加拿大", "蒙特婁": "加拿大",
    "倫敦": "英國", "牛津": "英國", "劍橋": "英國", "愛丁堡": "英國", "巴黎": "法國", "柏林": "德國", "慕尼黑": "德國",
    "布魯塞爾": "比利時", "維也納": "奧地利", "布拉格": "捷克", "華沙": "波蘭", "雪梨": "澳洲", "墨爾本": "澳洲",
    "布里斯本": "澳洲", "奧克蘭": "紐西蘭",
    "Japan": "日本", "Korea": "韓國", "Germany": "德國", "German": "德國", "France": "法國", "French": "法國",
    "United Kingdom": "英國", "Britain": "英國", "British": "英國", "Netherlands": "荷蘭", "Dutch": "荷蘭",
    "Switzerland": "瑞士", "Swiss": "瑞士", "Australia": "澳洲", "Canada": "加拿大", "Singapore": "新加坡",
    "Türkiye": "土耳其", "Turkey": "土耳其", "Czech": "捷克", "Poland": "波蘭",
    "United States": "美國", "USA": "美國", "New Zealand": "紐西蘭", "Sweden": "瑞典", "Ireland": "愛爾蘭",
}
# 雙邊簡稱：「台德」「臺日」「赴美」「赴英」
_ABBR = {"德": "德國", "日": "日本", "美": "美國", "法": "法國", "英": "英國", "韓": "韓國", "澳": "澳洲", "加": "加拿大",
         "荷": "荷蘭", "捷": "捷克", "波": "波蘭", "泰": "泰國", "越": "越南", "菲": "菲律賓", "星": "新加坡", "印": "印度"}
_ABBR_RE = re.compile(r"(?:[台臺]|赴)([德日美法英韓澳加荷捷波泰越菲星印])(?![國本拉洲大斯蘭律尼度門拿克南亞])")

# 只限指定學校、課程（學生無法自選學校）
_SCHOOLS_RE = re.compile(r"合作學校|合作大學|姊妹校|締約學校|指定學校|百大合作|參與學校|夥伴學校|向各課程申請|由.{0,4}學校提名|University")

# 「海地」常出現在「沿海地區」，標題比對不用它（區域清單仍保留）
_NAMES = sorted((set(COUNTRIES) | set(REGIONS) | set(ALIASES)) - {"海地"}, key=len, reverse=True)
_NAME_RE = re.compile("|".join(re.escape(n) for n in _NAMES))


def canon(name: str) -> str | None:
    name = name.strip()
    if name in REGIONS or name in COUNTRIES:
        return name
    return ALIASES.get(name)


def find_places(text: str) -> list[str]:
    """從一段文字找出國家或區域（最長名稱優先，避免「美洲」吃到「北美洲」的一部分）。"""
    out: list[str] = []
    if not text:
        return out

    def add(x):
        if x and x not in out:
            out.append(x)

    for m in _NAME_RE.finditer(text):
        add(canon(m.group(0)))
    for m in _ABBR_RE.finditer(text):
        add(_ABBR[m.group(1)])
    return out


def _cond(value, parsed, rule, snippet="", **extra):
    c = {"type": "location", "op": "in", "value": value, "hard": True, "parsed": parsed, "rule": rule,
         "snippet": snippet[:160]}
    c.update({k: v for k, v in extra.items() if v})
    return c


def infer(r: dict, src: dict | None = None) -> dict:
    """依序看：來源設定 → 來源給的國家欄位（圓夢基金）→ 標題。都讀不出來就標未判讀。"""
    src = src or {}
    title = " ".join(x for x in (r.get("title"), r.get("program_title")) if x)
    schools = bool(src.get("location_schools") or _SCHOOLS_RE.search(title))
    cfg = src.get("location")
    if cfg == "any":
        return _cond(None, True, "source_config", "來源設定：不限地點", any=True, schools=schools)
    if cfg:
        places = [canon(x) or x for x in (cfg if isinstance(cfg, list) else [cfg])]
        return _cond(places, True, "source_config", "限" + "、".join(places), schools=schools)
    if r.get("country"):
        places = [p for p in (canon(x) for x in re.split(r"[/／、,，]", r["country"])) if p]
        if places:
            return _cond(places, True, "source_field", "限" + "、".join(places), schools=schools)
    places = find_places(title)
    if places:
        return _cond(places, True, "title", "限" + "、".join(places), schools=schools)
    return _cond(None, False, "none", "簡章未讀出補助地點", schools=schools)


def apply(rounds: dict, sources: list[dict]) -> None:
    """每次執行都依目前規則重算所有梯次（含已截止的舊梯次）。來源不在這次清單裡的梯次保留原值。"""
    by_id = {s["id"]: s for s in sources}
    for r in rounds.values():
        if r["source"] not in by_id and any(c["type"] == "location" for c in r["conditions"]):
            continue
        loc = infer(r, by_id.get(r["source"]))
        r["conditions"] = [c for c in r["conditions"] if c["type"] != "location"] + [loc]


def labels() -> dict:
    return {"regions": {k: REGIONS[k] for k in REGION_ORDER}}
