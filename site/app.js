/* 出國補助搜索雷達：前端比對。所有比對都在瀏覽器內完成，不送出任何資料。
   條件寫在網址的 # 後面（不會傳到伺服器），方便分享給同學或老師。 */
"use strict";

const SISTER_SITE = { name: "升學總覽", url: "https://dautintan-collegesearch.static.hf.space" };
const FALLBACK_LINK = "https://depart.moe.edu.tw/ED2500/Content_List.aspx?n=67BD8E03DCFE9837";

const $ = (s) => document.querySelector(s);
const JUNIOR = ["jh7", "jh8", "jh9", "sh1", "sh2", "sh3"];
const STATUS = {
  closing: ["即將截止", "st-closing"], open: ["開放中", "st-open"], upcoming: ["尚未開放（預告）", "st-up"],
  rolling: ["依公告", "st-roll"], closed: ["已截止", "st-closed"],
};
const TYPE_NAME = { level: "身分年級", age: "年齡", birth: "出生日期", city: "就讀縣市" };
let DATA = null;

// ---------- 日期 ----------
function todayTaipei() {
  const p = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  return p; // YYYY-MM-DD
}
const dt = (s) => (s ? new Date(s + "T00:00:00") : null);
const daysBetween = (a, b) => Math.round((dt(b) - dt(a)) / 86400000);
function roc(s) {
  if (!s) return "";
  const [y, m, d] = s.split("-").map(Number);
  return `${y - 1911}年${m}月${d}日`;
}
function addYears(s, n) {
  const d = dt(s); d.setFullYear(d.getFullYear() + n);
  return d.toISOString().slice(0, 10);
}

function statusOf(r, today) {
  if (r.deadline) {
    if (today > r.deadline) return "closed";
    if (r.opens && today < r.opens) return "upcoming";
    return daysBetween(today, r.deadline) <= 14 ? "closing" : "open";
  }
  return r.status === "closed" ? "closed" : "rolling";
}
const myDeadline = (r) => r.school_deadline || r.deadline || null;

// ---------- 比對 ----------
// 回傳 "match" | "fail" | "unknown" | "skip"（軟條件不影響分組）
function evalCond(c, u, r) {
  if (c.type === "any") {
    const res = c.items.map((x) => evalCond(x, u, r));
    if (res.includes("match")) return "match";
    if (res.includes("unknown")) return "unknown";
    return "fail";
  }
  if (!["level", "age", "birth", "city"].includes(c.type)) return "skip";
  if (!c.parsed) return c.hard ? "unknown" : "skip";
  if (c.value === null || c.value === undefined) return "match"; // 讀得出來，而且沒有限制
  if (c.type === "level") {
    if (c.value.includes(u.level)) return "match";
    return (c.maybe_values || []).includes(u.level) ? "unknown" : "fail";
  }
  if (c.type === "city") {
    if (!u.city) return "unknown";
    return c.value.includes(u.city) ? "match" : "fail";
  }
  if (c.type === "age") {
    const ref = r.deadline || u.today;
    const age = u.birth ? ageAt(u.birth, ref) : u.age;
    if (age === null || age === undefined || Number.isNaN(age)) return "unknown";
    const { min, max, max_inclusive } = c.value;
    if (min !== null && min !== undefined && age < min) return "fail";
    if (max !== null && max !== undefined && (max_inclusive ? age > max : age >= max)) return "fail";
    return "match";
  }
  if (c.type === "birth") {
    const { from, to } = c.value;
    let lo, hi; // 申請者可能的出生日期範圍
    if (u.birth) { lo = hi = u.birth; }
    else if (u.age !== null && u.age !== undefined) {
      hi = addYears(u.today, -u.age);
      lo = addYears(u.today, -(u.age + 1));
    } else return "unknown";
    const okLo = !from || lo >= from, okHi = !to || hi <= to;
    if (okLo && okHi) return "match";
    if ((to && lo > to) || (from && hi < from)) return "fail";
    return "unknown";
  }
  return "skip";
}
function ageAt(birth, ref) {
  const b = dt(birth), d = dt(ref);
  let a = d.getFullYear() - b.getFullYear();
  if (d.getMonth() < b.getMonth() || (d.getMonth() === b.getMonth() && d.getDate() < b.getDate())) a--;
  return a;
}

function classify(r, u) {
  let ok = 0, unknown = [], fails = [];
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

function purposeHit(r, sel) {
  if (!r.purpose || !r.purpose.length) return true; // 目的讀不出來就不排除
  return r.purpose.some((p) => sel.includes(p));
}

// ---------- 表單與網址 ----------
function readForm() {
  const sel = [...document.querySelectorAll("#purposes input:checked")].map((x) => x.value);
  const ageV = $("#age").value.trim();
  return {
    level: $("#level").value, age: ageV === "" ? null : Number(ageV), birth: $("#birth").value || null,
    purposes: sel, city: $("#city").value, due: $("#due").value, channel: $("#channel").value, today: todayTaipei(),
  };
}
function validate(u) {
  if (!u.level) return "請選擇身分與年級。";
  if (u.age === null && !u.birth) return "請填年齡或出生日期其中一項。";
  if (!u.purposes.length) return "請至少選一項想做的事。";
  if (JUNIOR.includes(u.level) && !u.city) return "國中和高中職學生請選就讀學校所在縣市。";
  return "";
}
function toHash(u) {
  const p = new URLSearchParams();
  for (const k of ["level", "age", "birth", "city", "due", "channel"]) if (u[k] !== null && u[k] !== "") p.set(k, u[k]);
  if (u.purposes.length) p.set("p", u.purposes.join(","));
  return "#" + p.toString();
}
function fromHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (!p.has("level")) return false;
  $("#level").value = p.get("level") || "";
  $("#age").value = p.get("age") || "";
  $("#birth").value = p.get("birth") || "";
  $("#city").value = p.get("city") || "";
  $("#due").value = p.get("due") || "";
  $("#channel").value = p.get("channel") || "";
  const ps = (p.get("p") || "").split(",");
  document.querySelectorAll("#purposes input").forEach((x) => (x.checked = ps.includes(x.value)));
  return true;
}

// ---------- 畫面 ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function safeUrl(u) { return /^https:\/\//.test(u || "") ? u : ""; }

function targetSummary(r) {
  const L = DATA.labels.levels, parts = [];
  for (const c of r.conditions) {
    const list = c.type === "any" ? c.items : [c];
    for (const x of list) {
      if (!x.parsed || x.value === null || x.value === undefined) continue;
      if (x.type === "level") parts.push(x.value.map((v) => L[v]).join("、") + ((x.maybe_values || []).includes("univ") ? "（大學應屆畢業生也可能可以）" : ""));
      if (x.type === "age") {
        const { min, max, max_inclusive } = x.value;
        const has = (v) => v !== null && v !== undefined;
        if (has(min) && has(max)) parts.push(max_inclusive ? `${min}～${max} 歲` : `${min} 歲～未滿 ${max} 歲`);
        else if (has(min)) parts.push(`${min} 歲以上`);
        else if (has(max)) parts.push(max_inclusive ? `${max} 歲以下` : `未滿 ${max} 歲`);
      }
      if (x.type === "birth") parts.push(`${x.value.from ? roc(x.value.from) + "以後" : ""}${x.value.to ? roc(x.value.to) + "以前" : ""}出生`);
      if (x.type === "city") parts.push(`限${x.value.join("、")}學校`);
    }
    if (c.type === "any") parts.push("（年齡或年級符合其一即可）");
  }
  return parts.length ? parts.join("；") : "簡章未列明，請看簡章";
}

function card(r, res, u) {
  const st = STATUS[r._status] || STATUS.rolling;
  const cond = (t) => r.conditions.find((c) => c.type === t);
  const lang = cond("language"), eco = cond("economic");
  const go = safeUrl(r.detail_url) || safeUrl(r.url), pdf = safeUrl(r.pdf_url);
  let badge = "";
  if (res) {
    if (res.group === "yes") badge = `<span class="fit yes">符合 ${res.ok}/${res.ok} 項條件</span>`;
    else if (res.group === "maybe") badge = `<span class="fit maybe">符合 ${res.ok} 項，${res.unknown.length} 項請看簡章：${esc(res.unknown.join("、"))}</span>`;
    else badge = `<span class="fit no">不符合：${esc(res.fails.map((f) => f.label + (f.c.snippet ? `（${f.c.snippet.slice(0, 40)}…）` : "")).join("；"))}</span>`;
  }
  const dl = r.deadline
    ? `${roc(r.deadline)}${r.extended_from ? `（已從 ${roc(r.extended_from)} 延長）` : ""}`
    : "簡章未讀出截止日，請看官方公告";
  const schoolNote = r.channel === "school"
    ? `<div class="warn">要經學校推薦。${r.school_deadline ? `簡章寫學生要在 ${roc(r.school_deadline)} 前向學校申請；` : ""}各校校內截止日通常比官方早，請洽學校承辦老師。</div>` : "";
  const where = [r.country, r.city_abroad].filter(Boolean).join("・");
  return `<article class="card">
    <div class="head"><span class="st ${st[1]}">${st[0]}</span>${badge}</div>
    <h3>${esc(r.title)}</h3>
    <p class="org">${esc(r.organizer)}</p>
    <dl>
      <dt>截止日</dt><dd>${esc(dl)}${r.deadline_note ? `<br><small>${esc(r.deadline_note)}</small>` : ""}</dd>
      <dt>對象</dt><dd>${esc(targetSummary(r))}</dd>
      ${where || r.period ? `<dt>期間與地點</dt><dd>${esc([r.period, where].filter(Boolean).join("；"))}</dd>` : ""}
      ${r.quota ? `<dt>名額</dt><dd>${esc(r.quota)}</dd>` : ""}
      ${r.summary ? `<dt>內容</dt><dd>${esc(r.summary)}</dd>` : ""}
      <dt>語言門檻</dt><dd>${lang ? esc(lang.snippet) : "簡章未列"}</dd>
      ${eco ? `<dt>家庭經濟</dt><dd>${esc(eco.value)}（請看簡章）</dd>` : ""}
      <dt>申請管道</dt><dd>${r.channel === "school" ? "經所屬學校推薦" : r.channel === "self" ? "自己申請" : "請看簡章"}</dd>
      <dt>最後查核</dt><dd>${esc(r.last_checked || "")}${r.link_broken ? "　<b class='bad'>連結可能失效</b>" : ""}</dd>
    </dl>
    ${schoolNote}
    <div class="btns">
      ${go ? `<a class="primary" href="${esc(go)}" target="_blank" rel="noopener noreferrer">前往申請</a>` : ""}
      ${pdf ? `<a href="${esc(pdf)}" target="_blank" rel="noopener noreferrer">簡章 PDF</a>` : ""}
    </div>
    <p class="disc">資訊整理自官方公告，請以原網站最新內容為準。</p>
  </article>`;
}

function render(u) {
  const today = u.today;
  if (!DATA.rounds.length) {
    $("#results").innerHTML = `<p class="empty">資料準備中：每天早上 6 點自動抓取，第一次抓取完成後就會有結果。</p>`;
    return;
  }
  const live = DATA.rounds.filter((r) => (r._status = statusOf(r, today)) !== "closed");
  const shown = live.filter((r) => purposeHit(r, u.purposes))
    .filter((r) => !u.channel || !r.channel || r.channel === u.channel)
    .filter((r) => {
      if (!u.due) return true;
      const d = myDeadline(r);
      return !d || daysBetween(today, d) <= Number(u.due); // 沒有截止日的不排除
    });
  shown.sort((a, b) => (myDeadline(a) || "9999") < (myDeadline(b) || "9999") ? -1 : 1);
  const groups = { yes: [], maybe: [], no: [] };
  for (const r of shown) { const res = classify(r, u); groups[res.group].push(card(r, res, u)); }
  const total = groups.yes.length + groups.maybe.length;
  let html = `<p class="count">找到 <b>${groups.yes.length}</b> 項符合、<b>${groups.maybe.length}</b> 項可能符合（共 ${live.length} 項開放中或預告的補助）。</p>`;
  html += `<h2 class="g yes">符合</h2>` + (groups.yes.join("") || `<p class="empty">目前沒有全部條件都讀得出來而且符合的補助。</p>`);
  html += `<h2 class="g maybe">可能符合</h2>` + (groups.maybe.join("") || `<p class="empty">沒有。</p>`);
  html += `<details class="nofit"><summary>不符合（${groups.no.length}）</summary>${groups.no.join("")}</details>`;
  if (!total) {
    html += `<div class="panel tips"><p>結果是零。可以試試：多勾幾項「想做什麼」、把截止日改成不限，或到「歷史」看看去年的時程，提早準備。</p>
      <p>常年開放的入口：<a href="${FALLBACK_LINK}" target="_blank" rel="noopener noreferrer">教育部公費留學與各項獎學金專區</a></p></div>`;
  }
  $("#results").innerHTML = html;
}

function renderHistory() {
  const today = todayTaipei();
  const old = DATA.rounds.filter((r) => statusOf(r, today) === "closed")
    .sort((a, b) => (b.deadline || b.published || "") < (a.deadline || a.published || "") ? -1 : 1);
  $("#history").innerHTML = `<p class="count">已截止的 ${old.length} 項（保留三年），可以用來預估明年的時程。</p>` +
    old.map((r) => { r._status = "closed"; return card(r, null); }).join("");
}

function init(data) {
  DATA = data;
  const P = data.labels.purposes;
  $("#purposes").innerHTML = Object.entries(P).map(([k, v]) =>
    `<label class="chip"><input type="checkbox" value="${k}"> ${esc(v)}</label>`).join("");
  $("#city").innerHTML += data.labels.cities.map((c) => `<option>${esc(c)}</option>`).join("");
  $("#meta").textContent = `資料更新：${data.generated_at.replace("T", " ")}（台灣時間）`;
  if (SISTER_SITE.url) $("#sister").innerHTML = `・<a href="${esc(SISTER_SITE.url)}" target="_blank" rel="noopener">${esc(SISTER_SITE.name)}</a>`;
  $("#level").addEventListener("change", () => {
    $("#city-req").textContent = JUNIOR.includes($("#level").value) ? "必填" : "選填";
  });
  $("#f").addEventListener("submit", (e) => {
    e.preventDefault();
    const u = readForm(), err = validate(u);
    $("#form-err").textContent = err;
    if (err) return;
    history.replaceState(null, "", toHash(u));
    showTab("now");
    render(u);
  });
  $("#share").addEventListener("click", async () => {
    const u = readForm();
    const url = location.origin + location.pathname + toHash(u);
    try { await navigator.clipboard.writeText(url); $("#share-msg").textContent = "已複製。"; }
    catch { $("#share-msg").textContent = url; }
  });
  $("#tab-now").addEventListener("click", () => showTab("now"));
  $("#tab-hist").addEventListener("click", () => { renderHistory(); showTab("hist"); });
  if (fromHash()) $("#f").requestSubmit();
}
function showTab(t) {
  $("#tab-now").setAttribute("aria-selected", t === "now");
  $("#tab-hist").setAttribute("aria-selected", t === "hist");
  $("#results").hidden = t !== "now";
  $("#history").hidden = t !== "hist";
}

fetch("data.json", { cache: "no-cache" }).then((r) => r.json()).then(init).catch(() => {
  $("#results").innerHTML = `<p class="err">資料載入失敗，請重新整理。</p>`;
});
