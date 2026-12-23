"""抓取工具：有禮貌地抓頁面與 PDF。

- 每個網站兩次請求至少間隔 DELAY 秒
- 帶可辨識的 User-Agent
- 遵守 robots.txt
- 需要執行 JavaScript 的頁面（例如圓夢基金一覽表）用 Playwright 開無頭瀏覽器
"""
from __future__ import annotations

import io
import time
import urllib.robotparser
from urllib.parse import urlparse

import requests

UA = "GrantRadarBot/0.1 (Taiwan study-abroad grant finder; public listings only; once a day)"
DELAY = 3.0
TIMEOUT = 40

_last: dict[str, float] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_dead: set[str] = set()  # 這次執行中連續連不上的網站：後續請求直接跳過，避免整個排程超時
_conn_fails: dict[str, int] = {}
DEAD_AFTER = 3  # 同一網站連續幾次請求都連不上才跳過（單一 PDF 逾時不算整站掛掉）
_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"})


class FetchError(RuntimeError):
    pass


def _wait(host: str) -> None:
    t = _last.get(host, 0.0)
    gap = time.monotonic() - t
    if gap < DELAY:
        time.sleep(DELAY - gap)
    _last[host] = time.monotonic()


def allowed(url: str) -> bool:
    p = urlparse(url)
    root = f"{p.scheme}://{p.netloc}"
    if root not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = _session.get(root + "/robots.txt", timeout=15)
            if r.status_code == 200:
                rp.parse(r.text.splitlines())
            else:
                rp = None  # 沒有 robots.txt 視為允許
        except requests.RequestException:
            rp = None
        _robots[root] = rp
    rp = _robots[root]
    return True if rp is None else rp.can_fetch(UA, url)


def get(url: str, *, binary: bool = False, retries: int = 2):
    if not allowed(url):
        raise FetchError(f"robots.txt 不允許：{url}")
    host = urlparse(url).netloc
    if host in _dead:
        raise FetchError(f"{url}: 這次執行稍早已連不上 {host}，略過")
    err, conn_failed = None, False
    for i in range(retries + 1):
        _wait(host)
        try:
            r = _session.get(url, timeout=TIMEOUT, allow_redirects=True)
            if r.status_code == 200:
                _conn_fails[host] = 0
                if binary:
                    return r.content, r.url, r.headers.get("Content-Type", "")
                r.encoding = r.apparent_encoding if r.encoding in (None, "ISO-8859-1") else r.encoding
                return r.text
            err, conn_failed = f"HTTP {r.status_code}", False
            if 400 <= r.status_code < 500 and r.status_code != 429:
                break  # 403、404 等重試也不會變
        except requests.RequestException as e:  # 連線失敗重試
            err, conn_failed = str(e), True
        time.sleep(2 * (i + 1))
    if conn_failed:
        _conn_fails[host] = _conn_fails.get(host, 0) + 1
        if _conn_fails[host] >= DEAD_AFTER:
            _dead.add(host)
    else:
        _conn_fails[host] = 0
    raise FetchError(f"{url}: {err}")


def status(url: str) -> int:
    """連結檢查：回 HTTP 狀態碼，連不上回 0。"""
    host = urlparse(url).netloc
    if host in _dead:
        return 0
    _wait(host)
    try:
        r = _session.head(url, timeout=20, allow_redirects=True)
        if r.status_code in (403, 405, 501):  # 有些站不接受 HEAD
            r = _session.get(url, timeout=TIMEOUT, stream=True)
            r.close()
        return r.status_code
    except requests.RequestException:
        return 0


def pdf_text(url: str, max_pages: int = 25) -> tuple[str, str]:
    """下載 PDF 轉文字；回傳 (文字, 最終網址)。不保存 PDF 檔本身。"""
    import pdfplumber

    content, final, ctype = get(url, binary=True)
    if "pdf" not in ctype.lower() and not content[:5] == b"%PDF-":
        raise FetchError(f"不是 PDF：{url} ({ctype})")
    parts = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages[:max_pages]:
            parts.append(page.extract_text() or "")
    return "\n".join(parts), final


class Renderer:
    """用 Playwright 開無頭 Chromium，讀取需要 JavaScript 的頁面。"""

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self._ctx = self._browser.new_context(user_agent=UA, locale="zh-TW")
        self.page = self._ctx.new_page()
        return self

    def __exit__(self, *exc):
        self._browser.close()
        self._pw.stop()

    def open(self, url: str, wait_selector: str | None = None, timeout_ms: int = 30000) -> str:
        if not allowed(url):
            raise FetchError(f"robots.txt 不允許：{url}")
        _wait(urlparse(url).netloc)
        self.page.goto(url, wait_until="networkidle", timeout=timeout_ms)
        if wait_selector:
            try:
                self.page.wait_for_selector(wait_selector, timeout=timeout_ms)
            except Exception:
                pass
        return self.page.content()
