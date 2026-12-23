// 前端比對規則測試：node --test tests/js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const M = require(path.join(__dirname, "../../site/match.js"));

const TODAY = "2026-12-22";
const user = (o) => ({ level: "univ", age: null, birth: null, city: "", purposes: [], today: TODAY, ...o });
const lv = (value, extra = {}) => ({ type: "level", op: "in", value, hard: true, parsed: true, ...extra });
const age = (min, max, inc = true, extra = {}) =>
  ({ type: "age", op: "range", value: { min, max, max_inclusive: inc }, hard: true, parsed: true, ...extra });
const round = (conditions, extra = {}) => ({ conditions, purpose: [], deadline: null, ...extra });

test("目的不符只排序、不隱藏", () => {
  const r = round([], { purpose: ["degree"] });
  assert.equal(M.purposeHit(r, ["short"]), false);
  assert.equal(M.classify(r, user({ purposes: ["short"] })).group, "yes"); // 分組不受目的影響
  assert.equal(M.purposeHit(r, []), true);
});

test("「為佳／優先」開放的條件：沒列到的人判可能符合", () => {
  assert.equal(M.evalCond(lv(["grad"], { open: true }), user({ level: "univ" }), round([])), "unknown");
  assert.equal(M.evalCond(lv(["grad"]), user({ level: "univ" }), round([])), "fail");
  assert.equal(M.evalCond(age(18, 25, true, { open: true }), user({ age: 40 }), round([])), "unknown");
});

test("捷克短期進修：大學生不再被判不符合", () => {
  const c = lv(["univ", "vc45"], { maybe_values: ["master", "phd", "univ4"] });
  assert.equal(M.evalCond(c, user({ level: "univ" }), round([])), "match");
  assert.equal(M.evalCond(c, user({ level: "univ4" }), round([])), "match");
  assert.equal(M.evalCond(c, user({ level: "master" }), round([])), "unknown");
  assert.equal(M.evalCond(c, user({ level: "jh9" }), round([])), "fail");
});

test("五專與應屆畢業生", () => {
  // 五專前三年對到只寫高中職的補助 → 可能符合
  assert.equal(M.evalCond(lv(["sh1", "sh2", "sh3"]), user({ level: "vc13" }), round([])), "unknown");
  assert.equal(M.evalCond(lv(["vc13", "vc45"]), user({ level: "vc13" }), round([])), "match");
  // 應屆畢業生也是大學生
  assert.equal(M.evalCond(lv(["univ"]), user({ level: "univ4" }), round([])), "match");
  // 「具學士學位（含應屆畢業生）」：應屆畢業生符合、一般大學生可能符合
  const pl = lv(["grad", "master", "phd", "postdoc", "univ4"], { maybe_values: ["univ"] });
  assert.equal(M.evalCond(pl, user({ level: "univ4" }), round([])), "match");
  assert.equal(M.evalCond(pl, user({ level: "univ" }), round([])), "unknown");
});

test("只填年齡時，年齡邊界判可能符合", () => {
  const r = round([], { deadline: "2027-06-30" });
  // 今天 17 歲、截止日前可能滿 18 → 「未滿 18 歲」不能確定
  assert.equal(M.evalCond(age(15, 18, false), user({ age: 17 }), r), "unknown");
  assert.equal(M.evalCond(age(15, 18, false), user({ age: 16 }), r), "match");
  assert.equal(M.evalCond(age(15, 18, false), user({ age: 19 }), r), "fail");
  // 有出生日期時照確切日期算
  assert.equal(M.evalCond(age(15, 18, false), user({ birth: "2009-01-01" }), r), "fail");
  assert.equal(M.evalCond(age(15, 18, false), user({ birth: "2009-12-01" }), r), "match");
  // 年齡下限：今天 17、截止日前可能滿 18
  assert.equal(M.evalCond(age(18, 30), user({ age: 17 }), r), "unknown");
});

test("縣市台／臺視為相同", () => {
  const c = { type: "city", op: "in", value: ["台北市"], hard: true, parsed: true };
  assert.equal(M.evalCond(c, user({ city: "臺北市" }), round([])), "match");
  assert.equal(M.evalCond(c, user({ city: "新北市" }), round([])), "fail");
  assert.equal(M.evalCond({ ...c, open: true }, user({ city: "新北市" }), round([])), "unknown");
});

test("讀不出來的硬條件判可能符合", () => {
  const c = { type: "level", op: null, value: null, hard: true, parsed: false };
  assert.equal(M.classify(round([c]), user()).group, "maybe");
});

// ---------- 補助地點 ----------
const REG = { 亞洲: ["日本", "韓國", "新加坡", "土耳其"], 東南亞: ["新加坡"], 歐洲: ["德國", "法國", "英國", "土耳其"],
  歐盟: ["德國", "法國"], 北美洲: ["美國", "加拿大"], 中南美洲: ["巴拉圭"], 美洲: ["美國", "加拿大", "巴拉圭"] };
const loc = (value, extra = {}) => ({ type: "location", op: "in", value, hard: true, parsed: true, ...extra });

test("補助地點：沒選地方就不影響", () => {
  M.setRegions(REG);
  assert.equal(M.evalCond(loc(["日本"]), user({}), round([])), "skip");
  assert.equal(M.classify(round([loc(["日本"])]), user({})).group, "yes");
});

test("補助地點：國家與區域的對應", () => {
  M.setRegions(REG);
  const u = (place) => user({ place });
  assert.equal(M.evalCond(loc(["日本"]), u("日本"), round([])), "match");
  assert.equal(M.evalCond(loc(["日本"]), u("韓國"), round([])), "fail");
  assert.equal(M.evalCond(loc(["日本"]), u("亞洲"), round([])), "match");      // 想去亞洲，日本在亞洲
  assert.equal(M.evalCond(loc(["日本"]), u("東南亞"), round([])), "fail");
  assert.equal(M.evalCond(loc(["歐洲"]), u("德國"), round([])), "match");      // 補助限歐洲，德國在內
  assert.equal(M.evalCond(loc(["歐盟"]), u("英國"), round([])), "fail");
  assert.equal(M.evalCond(loc(["歐盟"]), u("歐洲"), round([])), "match");      // 兩個區域有交集
  assert.equal(M.evalCond(loc(["美洲"]), u("北美洲"), round([])), "match");
  assert.equal(M.evalCond(loc(["奧地利", "捷克"]), u("捷克"), round([])), "match");
  assert.equal(M.evalCond(loc(["土耳其"]), u("歐洲"), round([])), "match");    // 跨區國家兩邊都算
});

test("補助地點：讀不出來算可能符合，不限地點算符合", () => {
  M.setRegions(REG);
  const u = user({ place: "德國" });
  assert.equal(M.evalCond(loc(null, { parsed: false }), u, round([])), "unknown");
  assert.equal(M.evalCond(loc(null, { any: true }), u, round([])), "match");
  assert.equal(M.evalCond(loc(["日本"], { open: true }), u, round([])), "unknown");
  const res = M.classify(round([loc(["日本"])]), u);
  assert.equal(res.group, "no");
  assert.equal(res.fails[0].label, "補助地點");
});
