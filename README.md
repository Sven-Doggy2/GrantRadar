# 出國補助搜索雷達（GrantRadar）

幫國中生以上的學生找出國補助：每天自動抓補助單位的公告，把申請條件拆成可以比對的欄位，
學生在網頁上填年級、年齡、想做的事，就能看到「符合／可能符合／不符合」。半杯小九製作。

- **全程免費**：排程用公開程式庫的 GitHub Actions，網站是免費的 static Hugging Face Space，條件拆解只用規則，不接任何付費 API 或 LLM。
- **不收集使用者資料**：不用註冊、沒有分析或追蹤程式；比對只在瀏覽器裡做，分享用的條件寫在網址 `#` 後面，不會送到伺服器。
- **補助資料保留三年**：截止滿三年的梯次每天自動刪除（沒有截止日的用公告日起算）。GitHub 的版本紀錄仍會留有舊資料。
- **只收外部補助單位**，不收各校自設的校內補助。
- **不做人工審核**：讀不出來的條件標「請看簡章」，不拿來排除申請者。

## 第一階段來源

| 來源 | 抓法 |
|---|---|
| 教育部國際司：外國政府與民間機構留學獎學金資訊、海外獎學金資訊（亞洲、歐洲） | 列表表格＋簡章 PDF |
| 教育部國際司：海外獎學金資訊（美洲、大洋洲） | 列表表格＋各國彙整 PDF |
| 教育部國際司：公費留學考試、與世界百大合作設置獎學金、歐盟獎學金（只收標題含「簡章」的公告） | 列表表格＋簡章 PDF |
| 教育部留學獎學金甄試網站 | 公告列表＋簡章 PDF |
| 教育部青年發展署：青年百億海外圓夢基金（海外翱翔組兩個年齡組） | 圓夢一覽表（需執行 JavaScript，用 Playwright） |
| 臺北市政府教育局一般公告 | RSS，依標題關鍵字只留學生出國相關公告 |
| 新北市政府教育局電子公告 | 關鍵字搜尋（需執行 JavaScript，用 Playwright） |
| 國科會科教處計畫徵求、外交部新聞稿、臺北市青年局青年資源、原民會、客委會、駐台北韓國代表部、台達電子文教基金會、日本台灣交流協會、教育部學海計畫、法國在台協會 | 通用公告列表：標題要符合主題關鍵字又有徵件用語，再抓內頁全文與簡章 PDF |
| 臺北／新北青年局國際補助頁、Fulbright、Chevening、DAAD、蔣經國基金會、國合會海外實習、Eiffel、瑞士、Erasmus Mundus、NL Scholarship、澳洲 RTP、新加坡 SINGA、土耳其 | 單一計畫頁：單位每年更新同一頁，整頁全文＋簡章 PDF 當一筆 |

來源清單在 `sources.yaml`，`enabled: false` 可以暫停一個來源；`tolerate: 3` 表示連續失敗 3 天才列為異常寄信。

## 檔案

```
radar/            抓取與條件拆解程式
  fetch.py        有禮貌地抓網頁：每站間隔 3 秒、遵守 robots.txt、可辨識的 User-Agent
  extract.py      規則式條件拆解（年級、年齡、出生日期、縣市、截止日、申請管道、語言與經濟提示）
  parsers/        各來源的列表解析器
  collect.py      依來源類型抓列表
  pipeline.py     每日流程：抓取、拆條件、品質檢查、變更紀錄、狀態、三年刪除、連結檢查、輸出
  publish.py      把 site/ 上傳到 HF Space
site/             網站（index.html、app.js、style.css、每日產生的 data.json）
data/             每日資料（rounds.json、change_log.json、link_check.json、sources_state.json）
tests/            單元測試與測試用頁面
.github/workflows/daily.yml   每天台灣時間 06:00 執行
```

## 在自己的電腦上試跑（Windows）

```powershell
cd 出國補助搜索雷達
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
python -m pytest -q tests
python -m radar.pipeline --no-links
```

跑完後 `data/` 會有資料，`site/data.json` 是網站用的資料。要看網頁：

```powershell
cd site
python -m http.server 8000
```

再用瀏覽器開 http://localhost:8000 。

## 上線步驟（需要你自己做的部分）

1. 申請 GitHub 帳號，建立一個**公開**程式庫，把這個資料夾的內容推上去。
2. 在 Hugging Face 建立 static Space（例如 `DauTinTan/GrantRadar`），建立一個有寫入權限的 token。
3. 在 GitHub 程式庫的 Settings → Secrets and variables → Actions：
   - Secrets 新增 `HF_TOKEN`（上一步的 token）
   - Variables 新增 `HF_SPACE`，值是 Space 名稱，例如 `DauTinTan/GrantRadar`
4. 到 Actions 頁面手動執行一次 `daily-update`，之後每天台灣時間 06:00 自動執行。

## 異常通知

某個來源抓到 0 筆或抓取失敗時，那個來源當天不更新、舊資料不動，其他來源照常發布；
這次排程會顯示「失敗」，GitHub 會寄信給程式庫擁有者。

公開程式庫 60 天沒有活動時，GitHub 會停用排程。每天的資料更新會寫回程式庫，預期算是活動；
若仍被停用，到 Actions 頁面按一次重新啟用即可。
