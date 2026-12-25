# 63 種語言的匯入工具與關聯資料庫功能比較

收錄 **71 筆案例、63 種搜尋語言**。59 筆已開啟原文核對，涵蓋 51 種語言。另 12 筆只有搜尋摘要，保留作為查找線索，排除於比較統計與功能決策之外。[線上篩選](https://chen3033-3033.github.io/Linkbase/#research) · [逐筆搜尋詞、說明與來源](cases.csv)

## 哪些功能帶進了 Linkbase

| 參考來源 | 觀察到的做法 | Linkbase 的取捨 |
| --- | --- | --- |
| [DuckDB](https://duckdb.org/docs/1.4/data/csv/auto_detection)、[彰化縣衛生局](https://www.chshb.gov.tw/node/744) | 先辨識分隔字元，再預覽欄位 | 新增 `inspect`，看前三筆、總筆數及缺值。設定檔控制正式型別和分隔符號，以免誤改識別碼 |
| [日本 kintone](https://jp.kintone.help/k/ja/app/data/import_records/handling_import_errors)、[越南 MISA](https://qltshelp.misa.vn/knowledge-base/nhap-khau-ccdc/)、[冰島 RML](https://www.rml.is/static/files/RML_saudfjarraekt/2025/2025-05-23_burdar_og_lambaskraningar_leidb_v2.pdf#page=9) | 找出多筆錯列和原因，方便修正重試 | 新增 CLI 與 API 試匯報告，列資料筆次及可定位的欄名。提供 JSON，不複製整列原始資料 |
| [臺灣政府資料開放平臺](https://quality.data.nat.gov.tw/)、[法國 Validata](https://www.data.gouv.fr/posts/nouvelles-fonctionnalites-relatives-aux-schemas-de-donnees-sur-data-gouv-fr) | 分離品質測試與正式資料、依規格檢核 | 新增獨立的 HTTP 試匯，不需建立正式庫。結構錯誤中止，逐筆錯誤彙總 |
| [德國 ELSTER](https://www.elster.de/eportal/helpGlobal?themaGlobal=allgemeine_csv-anleitung)、[愛沙尼亞 e-arveldaja](https://abiinfo.rik.ee/earveldaja/andmeteimport) | 只要有一筆失敗便不寫入該批資料 | 保留整批撤回，補強 Python 自動提交模式。使用同一套規則檢查試匯和正式匯入 |
| [韓國 SOLAPI](https://solapi.com/guides/crm-data-import)、[SQLite](https://www.sqlite.org/foreignkeys.html) | 用多欄比對相同資料，以完整鍵值限制關聯 | 沿用複合主鍵及外鍵，試匯回報重複和無法對應的紀錄。沒有自動合併近似資料 |
| [amoCRM](https://www.amocrm.ru/support/starting_work/data_import)、[DBeaver](https://dbeaver.com/docs/dbeaver/Data-import/) | 重用匯入對應規則或自訂來源欄位 | 沿用 JSON 欄位對應。API 依主外鍵排列父子表，修正英文表名大小寫比對 |
| [Datasette](https://docs.datasette.io/_/downloads/en/0.25.2/pdf/#page=16) | 以 JSON API 提供 SQLite 資料 | 沿用本機唯讀查詢，新增無資料庫檔也能使用的預覽與試匯 |

依照公開文件描述自行實作。未納入會改寫既有資料的自動更新、雲端同步或推測性合併。檔案尚未選定時，這些功能需要額外的識別規則和存取權限。

## 用第二套資料實測

在完整原始碼根目錄執行。只下載後端套件時，請另取本目錄。使用新資料庫檔名即可保留原有資料。

```sh
python -X utf8 database.py validate research/config.json --json
python -X utf8 database.py --db comparison.sqlite3 init
python -X utf8 database.py --db comparison.sqlite3 import research/config.json
python -X utf8 database.py --db comparison.sqlite3 check
python -X utf8 database.py --db comparison.sqlite3 query "SELECT 語言名稱, 功能名稱, 產品或機構 FROM 案例 JOIN 語言 USING (語言代碼) JOIN 功能 USING (功能代碼) WHERE 查證狀態='已核對' AND 功能代碼='relations'"
```

[設定檔](config.json) 將 [語言](languages.csv) 和 [功能](topics.csv) 設為父表。[案例](cases.csv) 用兩個外鍵連回它們。[統計 SQL](analysis.sql) 依主要功能分組，只計入核對過的資料。三張表應在同一個外鍵群組內。

## 比較界線

以各語言的匯入、檢查、鍵值、匯出與查詢用語分別搜尋，先選有清楚操作流程的資料庫文件、地方資訊系統與開放資料平台，再補充試算表與其他相近的匯入流程。每筆保留原始查詢、來源連結、中文摘要、主要功能與查證狀態。查證指閱讀相符語言的文件或教材，沒有逐套登入操作。

同一語言可以有多個案例。地區依公開文件或服務標示，國際產品的翻譯頁可標為跨國。樣本反映所選文件涵蓋的功能，語言數不能用來推算國家數、市占或各國使用頻率。網站資料瀏覽區的舊版架構研究另行保留，兩批資料各自統計。
