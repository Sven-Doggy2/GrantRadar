from radar import location as L


def infer(title, **kw):
    src = kw.pop("src", None)
    return L.infer({"title": title, **kw}, src)


def test_title_country_and_city():
    assert infer("教育部辦理115年波蘭政府獎學金甄選簡章")["value"] == ["波蘭"]
    assert infer("大阪")["value"] == ["日本"]            # 各國彙整：駐外單位城市
    assert infer("加拿大溫哥華")["value"] == ["加拿大"]
    assert infer("澳大利亞")["value"] == ["澳洲"]
    assert infer("歐盟兼比利時地區")["value"] == ["歐盟", "比利時"]
    assert infer("2024年度日本台灣交流協會獎學金(短期留學生)")["value"] == ["日本"]  # 台灣不是目的地


def test_abbreviations():
    assert infer("2027台德(NSTC-DAAD) 青年暑期營計畫")["value"] == ["德國"]
    assert infer("Fulbright 攻讀學位獎助金(Graduate Study Award,赴美碩博士)")["value"] == ["美國"]
    assert infer("Chevening 志奮領獎學金(台灣,赴英一年制碩士)")["value"] == ["英國"]
    assert L.find_places("赴澳門研習 臺北市 沿海地區") == ["澳門"]


def test_region_longest_first():
    assert infer("蔣經國基金會|中華民國留學美洲地區博士論文獎學金")["value"] == ["美洲"]
    assert L.find_places("北美洲") == ["北美洲"]
    assert L.find_places("拉丁美洲") == ["中南美洲"]


def test_source_field_and_config():
    c = infer("從機器人啟航(MJ-9-2)", country="比利時/法國")
    assert c["value"] == ["比利時", "法國"] and c["rule"] == "source_field"
    c = infer("Erasmus Mundus 聯合碩士獎學金(向各課程申請)", src={"location": "歐洲"})
    assert c["value"] == ["歐洲"] and c["schools"]
    assert infer("某補助", src={"location": "any"})["any"]


def test_unknown_not_guessed():
    for t in ("115年公費留學考試簡章", "國合會大專青年海外技術協助服務計畫(海外實習)", "教育部辦理115年斯拉夫語夏令營獎學金甄選簡章"):
        c = infer(t)
        assert c["parsed"] is False and c["value"] is None
    c = infer("公布115年「教育部與世界百大合作設置獎學金」甄選簡章")
    assert c["parsed"] is False and c["schools"]


def test_apply_replaces_and_keeps_other_sources():
    rounds = {
        "a": {"source": "s1", "title": "日本", "conditions": [{"type": "location", "value": ["韓國"]}]},
        "b": {"source": "other", "title": "德國", "conditions": [{"type": "location", "value": ["法國"]}]},
    }
    L.apply(rounds, [{"id": "s1"}])
    assert [c["value"] for c in rounds["a"]["conditions"]] == [["日本"]]
    assert rounds["b"]["conditions"][0]["value"] == ["法國"]  # 這次沒跑的來源不動
