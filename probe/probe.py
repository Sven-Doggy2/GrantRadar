"""一次性探測：抓候選公告頁原始 HTML（requests 與 Playwright 各一份），存成 artifact 供撰寫解析器。"""
import sys, json, pathlib, urllib.robotparser
from urllib.parse import urlparse
import requests

UA = "GrantRadarBot/0.1 (Taiwan study-abroad grant finder; public listings only; once a day)"
out = pathlib.Path("probe_out"); out.mkdir(exist_ok=True)
report = {}
rows = [l.split() for l in pathlib.Path(sys.argv[1]).read_text().splitlines() if l.strip()]
from playwright.sync_api import sync_playwright
pw = sync_playwright().start(); br = pw.chromium.launch(); ctx = br.new_context(user_agent=UA, locale="zh-TW"); pg = ctx.new_page()
for name, url in rows:
    rec = {"url": url}
    root = "{0.scheme}://{0.netloc}".format(urlparse(url))
    try:
        rp = urllib.robotparser.RobotFileParser(); r = requests.get(root + "/robots.txt", headers={"User-Agent": UA}, timeout=20)
        rec["robots_status"] = r.status_code
        if r.status_code == 200:
            rp.parse(r.text.splitlines()); rec["robots_allowed"] = rp.can_fetch(UA, url)
            (out / f"{name}.robots.txt").write_text(r.text)
    except Exception as e:
        rec["robots_err"] = str(e)[:200]
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "zh-TW"}, timeout=30)
        rec["req_status"] = r.status_code; rec["req_len"] = len(r.content); rec["final"] = r.url
        r.encoding = r.apparent_encoding if not r.encoding or r.encoding.lower() == "iso-8859-1" else r.encoding
        (out / f"{name}.req.html").write_text(r.text)
    except Exception as e:
        rec["req_err"] = str(e)[:200]
    try:
        pg.goto(url, wait_until="networkidle", timeout=45000); pg.wait_for_timeout(2000)
        h = pg.content(); rec["pw_len"] = len(h); (out / f"{name}.pw.html").write_text(h)
    except Exception as e:
        rec["pw_err"] = str(e)[:200]
    report[name] = rec
    print(name, json.dumps(rec, ensure_ascii=False))
(out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
br.close(); pw.stop()
