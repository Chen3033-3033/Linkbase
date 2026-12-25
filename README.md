# Linkbase · 地端 SQLite 後端

用 JSON 指定主外鍵，把 CSV、TSV 或 Excel 匯入 SQLite。可直接呼叫 Python、命令列或本機 HTTP API。程式不需要網頁、雲端帳號或 AI 金鑰，也沒有載入 AI 模型。

先看 [建表與匯入](database.py)、[資料庫結構](schema.sql)、[HTTP 端點](server.py)、[上傳處理](ingest.py) 和 [關閉再重啟的整合測試](test_backend.py)。

[下載原始碼 ZIP](https://github.com/Chen3033-3033/Linkbase/archive/refs/heads/main.zip) · [測試及後端套件](https://github.com/Chen3033-3033/Linkbase/actions/workflows/backend.yml) · [跨國功能研究與第二套資料](https://github.com/Chen3033-3033/Linkbase/tree/main/research) · [唯讀展示](https://chen3033-3033.github.io/Linkbase/)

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

即使沒指定資料庫，也能使用下列兩個端點。每個檔案需傳檔名 `name` 與 Base64 內容 `data`，整個 JSON 請求上限為 32 MiB。上傳暫存於本機，完成後清理。

| POST 路徑 | JSON 欄位 | 結果 |
| --- | --- | --- |
| `/api/preview` | `files` | 各檔或工作表前三筆，及可用的既有表 |
| `/api/validate` | `files`、`tables` | 與 CLI 同格式的獨立試匯報告。HTTP 200 後仍需檢查 `ok`，結構錯誤回 400 |
| `/api/import` | `files`、`tables`、`confirm: true` | 需先指定 `--db`，成功後傳回批次編號 |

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

## 重跑測試

```sh
python -m pip install openpyxl==3.1.5
python -X utf8 -m unittest discover -v
```

[GitHub Actions](.github/workflows/backend.yml) 設定在 Windows 和 Linux 測試。兩邊通過後，main 分支才會打包指定的後端原始碼、測試與虛構範例。地端 SQLite、原始檔、備份和網頁均不在交付清單內。
