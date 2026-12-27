# Linkbase · 本機 SQLite 資料工作台

從 CSV、TSV 或 Excel 推斷候選鍵，核對 JSON 後匯入 SQLite。也可使用 25 張內建表，按主鍵增量更新。可直接呼叫 Python、命令列或本機 HTTP API。程式不需要網頁、雲端帳號或 AI 金鑰，也沒有載入 AI 模型。

先看 [建表與匯入](database.py)、[資料庫結構](schema.sql)、[HTTP 端點](server.py)、[上傳處理](ingest.py) 和 [關閉再重啟的整合測試](test_backend.py)。

[下載原始碼 ZIP](https://github.com/Chen3033-3033/Linkbase/archive/refs/heads/main.zip) · [測試及完整套件](https://github.com/Chen3033-3033/Linkbase/actions/workflows/backend.yml) · [跨國功能研究與第二套資料](https://github.com/Chen3033-3033/Linkbase/tree/main/research) · [唯讀展示](https://chen3033-3033.github.io/Linkbase/)

## 開啟前端

Windows 先安裝 Python 3.12，解壓後雙擊「開啟資料庫.cmd」。首次啟動會在同一目錄建立資料庫並載入 25 張空表，已有資料庫會保留。其他平台可依下節建立資料庫，再執行 `python -X utf8 server.py --db new.sqlite3`。服務僅監聽本機，使用期間保留終端視窗。Excel 另需 openpyxl。

| 位置 | 操作 |
| --- | --- |
| 資料工作台 | 以中英文表名、欄位名稱查找，查看主鍵和筆數。空白庫可安裝內建模型。 |
| 匯入資料 | 預覽 CSV、TSV 或 Excel，再按「推斷主鍵與外鍵」，核對後才提交。 |
| 查詢與更新 | 切換中文查詢、全文搜尋、增量更新及版本快照。三字以上搜尋需先建索引。 |
| 版本快照 | 選擇歷史版本，比較目前資料表的增刪改，或在原資料庫旁另存完整還原檔。 |
| SQL 查詢 | 在「我的資料庫」輸入 SELECT，按「索引建議」查看候選方案。 |
| 關聯圖 | 查看關聯、跳到資料表或下載 Mermaid 圖檔。 |

[GitHub Pages](https://chen3033-3033.github.io/Linkbase/) 提供唯讀模型範例庫及跨國研究庫，只含虛構或已公開的資料。要處理自己的檔案請啟動本機版。Pages 不會連到你的本機服務。

## 啟用 25 張內建表

用 Python 3.12 在專案根目錄執行。以下兩種方式擇一。

```sh
python -X utf8 database.py --db new.sqlite3 init --models
```

若已經有 Linkbase 資料庫，先保存快照，再安裝模型。

```sh
python -X utf8 database.py --db existing.sqlite3 snapshot
python -X utf8 database.py --db existing.sqlite3 models
python -X utf8 database.py --db existing.sqlite3 check
```

[22 組模型](research/us-models.sql) 包含 25 張空表、4 組外鍵及查詢索引。安裝時會登錄至匯入清單，來源為 SQL 檔，工作表欄標示模型表名。表名或索引衝突會撤回整組模型。一般 `init` 仍建立空白庫。應用程式不會自動連到外站或下載其資料。

以內建 park 表為例，將下面兩行存成 UTF-8 的 parks.csv。

```csv
park_code,name
demo,示範國家公園
```

```sh
python -X utf8 database.py --db new.sqlite3 merge park parks.csv
python -X utf8 database.py --db new.sqlite3 index-text park
python -X utf8 database.py --db new.sqlite3 search park 國家公園
python -X utf8 database.py --db new.sqlite3 ask "列出 park name包含公園"
python -X utf8 database.py --db new.sqlite3 er
```

## 沒有資料也能試

在專案目錄使用 Python 3.12。以下指令只靠標準函式庫，在記憶體載入 4 張虛構資料表，執行[跨表 SQL](範例/查詢.sql) 後釋放。

```sh
python -X utf8 database.py demo
```

顧客 001 的兩筆訂單共 6 件商品，金額為 295。顧客 003 沒有訂單，查詢仍會列出這位顧客。

## 拿到陌生資料，先看檔案再試匯

```sh
python -X utf8 database.py inspect 範例/顧客.csv
python -X utf8 database.py validate 範例/設定.json --json
```

`inspect` 不開啟資料庫。JSON 包含欄名、全檔筆數、各欄缺值數、前三筆樣本。CSV 依標題前 4,096 字元推測分隔符號，無法辨認時用逗號並標記 `fallback`。可傳 `--delimiter ";"` 指定。Excel 請傳 `--sheet 工作表名稱`。樣本含原資料，分享前請先確認內容。

`validate` 在空白記憶體庫執行相同建表與寫入規則，只檢查本批檔案之間的關聯，不讀取既有資料庫。省略 `--json` 會顯示文字摘要。報告的 `groups` 依實際外鍵分組，若有多組，請確認是否漏設關聯。

- 資料錯誤會讓指令以狀態碼 1 結束。JSON 仍寫到標準輸出，可檢查 `ok`、`tables`、`error_count` 及 `errors`。每筆只列第一個問題，超過 100 筆時 `truncated` 為真，總數仍包含其餘錯列。
- `record` 從標題後第一筆算 1，引號內換行仍算一筆。能定位到單欄時提供對應後的 `column`，否則為 null。父表錯列會影響後續外鍵判斷，請先修父表再重跑。
- 無法讀檔、標題或設定錯誤、CSV 語法損壞等整批問題會直接停止，將原因寫到標準錯誤。這種情況沒有逐筆報告。

## 自動找出主鍵和關聯

```sh
python -X utf8 database.py infer 範例/訂單明細.csv 範例/訂單.csv 範例/顧客.csv 範例/商品.csv -o 範例/建議.json
python -X utf8 database.py validate 範例/建議.json --json
```

`infer` 讀取同一目錄內的 CSV、TSV 或 XLSX 各工作表，先找非空且全檔唯一的識別碼，再嘗試兩個識別欄的組合。缺少識別欄時會嘗試其他唯一單欄。用同名欄或 users.id 與 orders.user_id 等命名方式配對，核對所有子鍵皆能找到父鍵，略過有多個相符父表的候選。輸出依父表先後排序，已有檔案不會被覆蓋。

這是本批資料的候選關係。姓名恰好唯一、樣本太少、缺值或異名欄位都可能影響推斷。請檢查設定，必要時修改主外鍵和 types。預設欄位為 TEXT，可保留前導零。要加總的欄位請設為 INTEGER 或 REAL。

## 寫入地端再查回

下列指令分別啟動獨立程序。第一次執行時選擇新的檔名，之後可直接用同檔查詢。

```sh
python -X utf8 database.py validate 範例/設定.json
python -X utf8 database.py --db trial.sqlite3 init
python -X utf8 database.py --db trial.sqlite3 import 範例/設定.json
python -X utf8 database.py --db trial.sqlite3 query "SELECT 顧客姓名, 訂單編號 FROM 顧客 JOIN 訂單 USING (顧客編號)"
python -X utf8 database.py --db trial.sqlite3 check
```

正式匯入只新增資料表，可參照已登錄的父表。表名已存在、鍵值重複或外鍵找不到父表紀錄時會整批撤回。Python 直接呼叫 `database.import_batch(connection, config_path)` 時，請傳入已初始化且沒有進行中交易的 SQLite 連線和設定檔 Path。

## 增量更新與版本還原

`merge 表名 檔案` 一次更新一張已登錄表，Excel 加 `--sheet 工作表名`。標題須包含資料表的全部欄位，順序可不同。主鍵已存在時只改動不同的紀錄，新鍵會新增，檔案中未出現的舊列保留。空欄位會寫入 NULL。批內重複鍵、外鍵錯誤或型別錯誤會整批撤回。更新多表時先處理父表。

```sh
python -X utf8 database.py --db trial.sqlite3 merge 商品 範例/商品.csv
python -X utf8 database.py --db trial.sqlite3 history
python -X utf8 database.py --db trial.sqlite3 changes 版本檔名 商品
python -X utf8 database.py --db trial.sqlite3 restore 版本檔名 restored.sqlite3
```

用 history 列出的實際檔名替換「版本檔名」。merge 回傳 received、changed 和 snapshot。每次寫入前會在資料庫旁的 `.history` 目錄保留完整快照，重送相同資料或後續寫入失敗也可能留下快照。快照包含本機資料，請留意磁碟用量並自行管理保留期限。一般 import 不自動建立歷史檔，可先用 snapshot。changes 依完整主鍵比較新增、刪除和修改筆數，要求兩版欄位結構一致。restore 驗證後另存新檔，絕不覆蓋正式庫。確認後以 `--db restored.sqlite3` 開啟該版本。

## 查詢與效能工具

以下以已匯入範例設定的 trial.sqlite3 示範。

```sh
python -X utf8 database.py --db trial.sqlite3 ask "顧客有幾筆？"
python -X utf8 database.py --db trial.sqlite3 ask "加總 訂單明細的數量 成交單價大於50"
python -X utf8 database.py --db trial.sqlite3 advise "SELECT 顧客編號 FROM 顧客 WHERE 顧客姓名='小禾'"
python -X utf8 database.py --db trial.sqlite3 index-text 商品
python -X utf8 database.py --db trial.sqlite3 search 商品 筆記本
python -X utf8 database.py --db trial.sqlite3 er
```

- ask 是離線中文句型解析器。支援「列出 表名」「查詢 表名的欄名」「統計 表名」「表名有幾筆」「加總 表名的欄名」，可用空格接一個「欄名等於值、大於、小於、包含」條件。欄名與表名須符合目錄，限不含空格的名稱。輸出唯讀 SQL、參數及最多 100 筆結果。
- advise 對指定 SELECT 做 EXPLAIN QUERY PLAN，在暫存副本逐一嘗試單欄索引，列出改用索引查找或減少暫存排序的計畫。會佔用額外磁碟空間。只提供建議，實際延遲需另測。
- index-text 每表建立一次，需 SQLite 支援 FTS5 trigram。新增、更新及刪除會由觸發器同步。search 將詞當作字面片語，三字以上用全文索引，較短詞逐列搜尋，最多 100 筆。
- er 依已登錄表與外鍵產生 Mermaid erDiagram 原始碼，標示主鍵、外鍵及複合欄位。可貼到支援 Mermaid 的 Markdown 程式碼區塊顯示。

## 匯出結構目錄

```sh
python -X utf8 database.py --db trial.sqlite3 catalog
python -X utf8 database.py --db trial.sqlite3 catalog --counts
```

唯讀輸出與 HTTP schema 共用的 JSON。tables 列出各表與檢視的欄位、型別、主鍵順序和來源，links 保留複合外鍵配對順序，groups 列出由外鍵相連的匯入表。預設 count 為 null，可避免逐表計數。加上 --counts 才查目前筆數，source.rows 始終是當初匯入筆數。分享前請檢查表名、相對路徑和工作表名。

新匯入的表若同時有 (地區) 與 (地區, 站號) 兩組外鍵，會保留兩項約束，共用較長的索引。舊資料庫的索引維持原狀。見 [22 個美國公開資料庫的設計比較與索引實測](https://github.com/Chen3033-3033/Linkbase/blob/main/research/README.md) 和 [SQLite 範例](https://github.com/Chen3033-3033/Linkbase/blob/main/research/us-models.sql)。

## 換資料來源

複製[設定範例](範例/設定.json)，讓父表排在子表前面。檔案相對於設定檔存放。欄名不同時可用 `rename` 對應，主鍵、外鍵和 `types` 一律使用對應後的欄名。

```json
{
  "tables": [
    {
      "name": "站點",
      "file": "stations.csv",
      "delimiter": ";",
      "rename": {"station_id": "代碼", "station_name": "站名"},
      "primary_key": ["代碼"]
    }
  ]
}
```

CSV 預設逗號，TSV 預設 Tab，兩者都用 UTF-8。匯入時請將確認後的分隔符號寫入設定，`inspect` 不會替你修改設定。Excel 另安裝 `openpyxl==3.1.5` 並指定 `sheet`。欄位預設文字，鍵值可用文字或整數，保留前導零請用文字。資料意義或關聯改變時，仍需更新鍵值設定和相關查詢。

## 只開 API

```sh
python -X utf8 server.py --api-only --db trial.sqlite3 --port 8765
```

省略 `--db trial.sqlite3` 可直接用唯讀的 `demo`。服務只監聽 `127.0.0.1`，按 Ctrl+C 結束。另一個終端可先用 `GET /` 查看可用資料庫和端點，或在 PowerShell 執行下列查詢。

```powershell
$url = 'http://127.0.0.1:8765'
$body = '{"db":"demo","sql":"SELECT COUNT(*) AS orders FROM 訂單"}'
$result = Invoke-RestMethod "$url/api/query" -Method Post -Headers @{Origin=$url} -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($body))
$result.rows[0][0]  # 預期 3 筆訂單
```

查詢端點僅接受唯讀 SELECT 或 WITH。將 `db` 設成 `main` 可讀取指定的地端檔。這是本機單人服務，請勿直接對外開放。

預覽、推斷與試匯可不指定資料庫。每個檔案需傳檔名 `name` 與 Base64 內容 `data`，整個 JSON 請求上限為 32 MiB。上傳暫存於本機，完成後清理。

| POST 路徑 | JSON 欄位 | 結果 |
| --- | --- | --- |
| `/api/preview` | `files` | 各檔或工作表前三筆，及可用的既有表 |
| `/api/infer` | `files` | 推斷本批資料的 tables，核對後傳給 validate 或 import |
| `/api/validate` | `files`、`tables` | 與 CLI 同格式的獨立試匯報告。HTTP 200 後仍需檢查 `ok`，結構錯誤回 400 |
| `/api/import` | `files`、`tables`、`confirm: true` | 需先指定 `--db`，成功後傳回批次編號 |
| `/api/merge` | `files`、`table`、`confirm: true`，可選 sheet、delimiter | 一個檔案，需指定正式庫。回傳 received、changed、snapshot |

另有三個唯讀 POST 端點，均傳入 db。使用 `/api/ask` 加 question 取得 sql、params、columns、rows，`/api/search` 加 table 和 term 取得搜尋結果，`/api/er` 回傳 mermaid 文字。本機版可用 GET /api/info 查詢資料庫和端點。POST /api/history、/api/changes、/api/advise 分別傳入 db、db 與 version 和 table、db 與 sql。管理端點限 db 為 main。POST /api/models、/api/snapshot、/api/index-text、/api/restore 均須傳入 db 及 confirm 為 true，建立索引另傳 table，還原另傳 version。還原檔名由伺服器產生。

下面的 Python 範例只做試匯。正式匯入請參考[實際請求與重啟驗證](test_backend.py)。

```python
import base64, json
from urllib.request import Request, urlopen

url = "http://127.0.0.1:8765"
csv = "id,name\n001,A\n001,B\n"
body = {
    "files": [{"name": "items.csv", "data": base64.b64encode(csv.encode()).decode()}],
    "tables": [{"name": "items", "file": "items.csv", "primary_key": ["id"]}],
}
req = Request(url + "/api/validate", data=json.dumps(body).encode(),
              headers={"Origin": url, "Content-Type": "application/json"})
with urlopen(req, timeout=10) as response:
    print(json.load(response)["errors"])  # 第 2 筆主鍵重複
```

## 後端查表與資料字典

沿用上方的 Origin 與 JSON 標頭，POST 到 `/api/table`。例如查成交單價介於 75 至 120（不含 120）的訂單明細，依單價遞增，每頁一筆。

```json
{
  "db": "demo", "table": "訂單明細",
  "fields": ["訂單編號", "成交單價"],
  "filters": [
    {"field": "成交單價", "op": "gte", "value": 75},
    {"field": "成交單價", "op": "lt", "value": 120}
  ],
  "sort": "成交單價", "page": 1, "size": 1, "include_total": false
}
```

預期回應為 `{"columns":["訂單編號","成交單價"],"rows":[["O002",75]],"has_more":true}`。

- 省略 `fields` 回傳全部欄位。指定時按清單順序輸出，不得重複。搜尋、比對與排序仍可用整張表的欄位。
- `filters` 支援 `gt/gte/lt/lte`（大於、大於等於、小於、小於等於），與精確比對 `match`、全欄文字搜尋 `search` 取交集。比較採 SQLite 欄位型別規則，數量請匯入為 INTEGER 或 REAL，文字日期請統一為 YYYY-MM-DD。
- `size` 為 1–200，預設 25。預設回傳精確 `total`。設 `include_total: false` 時多讀一筆判斷 `has_more`，為真時將 page 加一。每次請求有獨立快照。
- POST `/api/schema` 傳 `{"db":"demo","counts":false}` 可略過逐表計數，這時 count 為 null。欄位的 required 表示必填。匯入表的 source 含批次、UTC 時間、相對檔名、工作表與當時筆數（batch、imported_at、file、sheet、rows），其他表與檢視表為 null。

[22 個美國資料庫的 API 比較與查詢測試](https://github.com/Chen3033-3033/Linkbase/tree/main/research)

## 重跑測試

```sh
python -m pip install openpyxl==3.1.5
python -X utf8 -m unittest discover -v
```

[GitHub Actions](.github/workflows/backend.yml) 設定在 Windows 和 Linux 測試。兩邊通過後，main 分支會將本機前端、後端、測試和虛構範例打包成 Linkbase。地端 SQLite、原始檔和備份均不在交付清單內。完整原始碼另含 test_ui.cjs，可用 Node.js、Playwright 與 Chrome 執行 node --test test_ui.cjs。研究庫專用測試只在本機存在該檔時執行。
