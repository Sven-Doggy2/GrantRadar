/* 出國補助搜索雷達：比對規則（瀏覽器與測試共用，不送出任何資料）。
   原則：讀不準的條件一律算「可能符合」，只有讀得很確定才判「不符合」。 */
"use strict";
(function (root) {
  const TYPE_NAME = { level: "身分年級", age: "年齡", birth: "出生日期", city: "就讀縣市", location: "補助地點" };
  // 區域 → 國家（由 data.json 的 labels.regions 提供）
  let REGIONS = {};
  function setRegions(r) { REGIONS = r || {}; }
  const membersOf = (p) => (REGIONS[p] ? REGIONS[p] : [p]);
  // 補助地點與學生想去的地方有沒有交集：國家相同、國家在區域內、或兩個區域有共同國家
  function placesMeet(grantPlaces, want) {
    const w = new Set(membersOf(want));
    return grantPlaces.some((g) => g === want || membersOf(g).some((x) => w.has(x)));
  }

  // 只有補助明確限定地點、而且學生選的地方不在其中，才判不符合
  function evalLocation(c, u) {
    if (!u.place) return "skip";            // 學生沒選地點：不影響
    if (!c.parsed) return "unknown";        // 讀不出補助地點：可能符合
    if (c.any || !has(c.value)) return "match";
    if (placesMeet(c.value, u.place)) return "match";
    return c.open ? "unknown" : "fail";
  }
  // 選單上的身分跟簡章用語對不上時，視為「可能符合」的相近身分
  const LEVEL_NEAR = {
    vc13: ["sh1", "sh2", "sh3"], // 五專前三年與高中職同年齡層，常被一起列入
    vc45: ["univ"],              // 五專後二年屬大專
    univ: ["univ4"],             // 大學生可能就是應屆畢業生
    univ4: ["grad"],             // 應屆畢業生可能算「即將取得學位」
  };

  const dt = (s) => (s ? new Date(s + "T00:00:00") : null);
  function addYears(s, n) {
    const d = dt(s); d.setFullYear(d.getFullYear() + n);
    return iso(d);
  }
  function addDays(s, n) {
    const d = dt(s); d.setDate(d.getDate() + n);
    return iso(d);
  }
  function iso(d) {
    const p = (x) => String(x).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }
  function ageAt(birth, ref) {
    const b = dt(birth), d = dt(ref);
    let a = d.getFullYear() - b.getFullYear();
    if (d.getMonth() < b.getMonth() || (d.getMonth() === b.getMonth() && d.getDate() < b.getDate())) a--;
    return a;
  }
  const normCity = (s) => (s ? String(s).replace(/台/g, "臺") : s);
  const has = (v) => v !== null && v !== undefined;

  function ageOk(age, v) {
    if (has(v.min) && age < v.min) return false;
    if (has(v.max) && (v.max_inclusive ? age > v.max : age >= v.max)) return false;
    return true;
  }

  // 只填年齡時，可能的出生日期範圍
  function birthRange(u) {
    if (u.birth) return [u.birth, u.birth];
    if (!has(u.age) || Number.isNaN(u.age)) return null;
    return [addDays(addYears(u.today, -(u.age + 1)), 1), addYears(u.today, -u.age)];
  }

  function evalLevel(c, u) {
    const L = u.level, val = c.value;
    if (val.includes(L)) return "match";
    if (L === "univ4" && val.includes("univ")) return "match"; // 應屆畢業生也是大學生
    if ((c.maybe_values || []).includes(L)) return "unknown";
    if (L === "univ4" && (c.maybe_values || []).includes("univ")) return "unknown";
    if ((LEVEL_NEAR[L] || []).some((x) => val.includes(x))) return "unknown";
    return c.open ? "unknown" : "fail";
  }

  // 回傳 "match" | "fail" | "unknown" | "skip"（軟條件不影響分組）
  function evalCond(c, u, r) {
    if (c.type === "any") {
      const res = c.items.map((x) => evalCond(x, u, r));
      if (res.includes("match")) return "match";
      if (res.includes("unknown")) return "unknown";
      return "fail";
    }
    if (c.type === "location") return evalLocation(c, u);
    if (!["level", "age", "birth", "city"].includes(c.type)) return "skip";
    if (!c.parsed) return c.hard ? "unknown" : "skip";
    if (!has(c.value)) return "match"; // 讀得出來，而且沒有限制
    let res = "skip";
    if (c.type === "level") {
      if (!u.level) return "unknown";
      return evalLevel(c, u);
    }
    if (c.type === "city") {
      if (!u.city) return "unknown";
      res = c.value.map(normCity).includes(normCity(u.city)) ? "match" : "fail";
    }
    if (c.type === "age") {
      // 年齡以截止日計；沒有截止日用今天
      const ref = (r && r.deadline && r.deadline > u.today) ? r.deadline : u.today;
      const br = birthRange(u);
      if (!br) return "unknown";
      // 最年輕與最年長兩種可能都看：兩者都不符合才判不符合
      const ok = [ageOk(ageAt(br[1], ref), c.value), ageOk(ageAt(br[0], ref), c.value)];
      res = ok[0] && ok[1] ? "match" : !ok[0] && !ok[1] ? "fail" : "unknown";
    }
    if (c.type === "birth") {
      const { from, to } = c.value;
      const br = birthRange(u);
      if (!br) return "unknown";
      const [lo, hi] = br;
      const okLo = !from || lo >= from, okHi = !to || hi <= to;
      if (okLo && okHi) res = "match";
      else if ((to && lo > to) || (from && hi < from)) res = "fail";
      else res = "unknown";
    }
    // 簡章寫「為佳」「優先」「不在此限」：沒列到的人也可能可以
    return res === "fail" && c.open ? "unknown" : res;
  }

  function classify(r, u) {
    let ok = 0;
    const unknown = [], fails = [];
    for (const c of r.conditions) {
      const res = evalCond(c, u, r);
      if (res === "skip") continue;
      const label = c.type === "any" ? "年齡或年級" : TYPE_NAME[c.type];
      if (res === "match") ok++;
      else if (res === "unknown") unknown.push(label);
      else fails.push({ label, c });
    }
    const group = fails.length ? "no" : unknown.length ? "maybe" : "yes";
    return { group, ok, unknown, fails };
  }

  // 類型是程式自動判斷的：只拿來排序，不拿來隱藏
  function purposeHit(r, sel) {
    if (!sel || !sel.length) return true;
    if (!r.purpose || !r.purpose.length) return true;
    return r.purpose.some((p) => sel.includes(p));
  }

  const api = { TYPE_NAME, LEVEL_NEAR, evalCond, classify, purposeHit, ageAt, addYears, normCity, birthRange, setRegions, placesMeet };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GrantMatch = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
