# 63 種語言的匯入工具與關聯資料庫功能比較

收錄 **71 筆案例、63 種搜尋語言**。59 筆已開啟原文核對，涵蓋 51 種語言。另 12 筆只有搜尋摘要，保留作為查找線索，排除於比較統計與功能決策之外。[線上篩選](https://chen3033-3033.github.io/Linkbase/#research) · [逐筆搜尋詞、說明與來源](cases.csv)

## 美國 22 個公開資料庫的設計比較

[可執行的 SQLite 模型](us-models.sql) 按下表順序編號，01–12 為原有案例，13–22 為新增案例。這 25 張表是依公開介面設計的最小範例，主鍵、索引與版本策略是本專案的選擇。公開文件與網頁請求無法證明營運者的內部結構。在 Linkbase 使用 `init --models` 或 `models` 安裝。請透過核心指令載入，讓來源、表名與關聯同步登錄，詳見[使用說明](../README.md)。

### 新增 10 個英文案例

| 編號與官方來源 | 公開概念 | 範例表 | 建模取捨 |
| --- | --- | --- | --- |
| 13 [EPA AQS](https://aqs.epa.gov/aqsweb/documents/data_api.html) | 州、郡、站點與測量參數 | `aqs_sample` | 巢狀地區代碼依序組鍵，保留前導零。 |
| 14 [NOAA Climate Data Online](https://www.ncei.noaa.gov/cdo-web/webservices/v2) | 資料集、測站與資料型別 | `cdo_availability` | 用三欄記錄哪些測項可用，缺測不可當作零。 |
| 15 [Urban Institute Education Data Portal](https://educationdata.urban.org/documentation/index.html) | 教育層級、資料來源、學年 | `school_directory` | 校名會變，保存學校代碼與學年。 |
| 16 [Library of Congress](https://www.loc.gov/apis/json-and-yaml/requests/endpoints/) | 館藏項目與數位資源連結 | `loc_resource` | 一本書可有多個資源，用子表保留各個連結。 |
| 17 [Data.gov](https://resources.data.gov/catalog-api/) | 目錄紀錄、標題與發布者 | `data_gov_record` | 以識別碼串接，另存展示標題。 |
| 18 [FDIC BankFind](https://banks.data.fdic.gov/bankfind-suite/bankfind/) | 機構、證書號碼與歷史查找 | `bank_snapshot` | 按日期保存名稱。依搜尋摘要，讀取器只取得頁名。 |
| 19 [OpenAlex](https://help.openalex.org/data/works/) | 作品、署名和作者 | `authorship` | 用作品與署名順序定位，另建反向作者索引。 |
| 20 [National Park Service](https://www.nps.gov/subjects/developer/get-started.htm) | 以 parkCode 篩選公園 | `park` | 保留公園代碼，名稱供顯示。 |
| 21 [USGS Earthquake Scenarios](https://earthquake.usgs.gov/scenarios/feed/v1.0/geojson.php) | GeoJSON 事件識別碼、時間及更新時間 | `scenario_revision` | 以更新時間區分版本。這是模擬情境資料。 |
| 22 [USDA FoodData Central](https://fdc.nal.usda.gov/data-documentation/) | 食品資料類型、定義、來源及更新頻率 | `food_data_type` | 將資料集說明與食品明細分開。 |

### 2026-12-28 公開文件實測

使用 reverse-api-engineer 0.19.0、Codex 和獨立 Chrome。此版沒有 batch 子命令，分成 USDA 比較表與其餘 21 個固定網址兩次產生讀取器。後者用英文請求逐頁讀取公開 HTML 標題或 JSON 頂層鍵，Chrome 另核對 Census。沒有登入、探測私有介面或下載整庫。可讀標題僅確認文件內容，模型另參照各列官方說明。

| 結果 | 案例與證據 |
| --- | --- |
| 取得有意義的標題、表頭或鍵（15） | Census 的 Vintage、Dataset Name 等表頭，BEA、Treasury 的文件標題，USGS Water 的 id、links、title、description、keywords，NCBI PMC、openFDA，以及新增 13–17、19–22。USDA 讀到五類資料與三個比較項目。 |
| 僅部分頁面（2） | ClinicalTrials.gov 只見搜尋提示，FDIC 只有頁名。 |
| 讀取器未取得（5） | BLS、EIA、SEC、USAspending 回傳 HTTP 403，未繞過限制。FRED 逾時後重試仍失敗，另參考[版本日期文件](https://fred.stlouisfed.org/docs/api/fred/series_vintagedates.html)。 |

NCBI PMC、ClinicalTrials.gov、openFDA 初次 TLS 驗證失敗，補入 Python 隨附的 CA 憑證再讀取成功，全程驗證憑證。以下保留前次研究的取樣範圍。

### 原有 12 個案例

下表依英文官方文件與範例整理公開資料模型。另讀取 Census 的 JSON。Treasury、USGS 和 ClinicalTrials.gov 的即時範例未能透過研究工具取得，其餘案例依文件分析。未探測私有端點，也無法由公開 API 推定內部實體表或索引。

| 官方來源 | 公開介面提供的結構 | Linkbase 的實作或建模建議 |
| --- | --- | --- |
| [Census ACS](https://api.census.gov/data/2025/acs.html) | 年份 → 資料集 → 群組 → 變數。實讀 [變數 JSON](https://api.census.gov/data/2023/acs/acs5/variables/B01001_001E.json) 可見 name、label、predicateType、group。 | 結構回傳型別、主鍵順序及必填狀態，保留原欄名。 |
| [FRED](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) | 序列的觀測期與資料修訂期可分開指定。 | 匯入時間與業務日期分開。批次只能說明來源，不能還原歷史版本。 |
| [BLS](https://www.bls.gov/developers/api_signature.htm) | 序列下含年度、期別、數值與註腳。 | 同一序列跨期可用複合主鍵，註腳另建子表。 |
| [BEA](https://apps.bea.gov/API/docs/) | 統計資料與描述資料集的中繼資料可分別取得。 | 用 counts=false 查看結構，不逐表統計。 |
| [EIA](https://www.eia.gov/opendata/documentation.php) | 路徑的中繼資料描述可選維度，查詢可限定 sectorid 等條件。 | 以 match 精確選維度，filters 指定區間。 |
| [Treasury Fiscal Data](https://fiscaldata.treasury.gov/api-documentation/) | 資料表端點分開指定 fields、filter、sort 和頁面。 | 把投影、條件與排序分開，允許依未輸出的欄位排序。 |
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | 公司 CIK、分類標準、概念標籤與單位共同界定財務事實。 | 識別碼保留 TEXT，同名指標跨單位不可直接加總。 |
| [USGS Water Data](https://api.waterdata.usgs.gov/ogcapi/v1/collections/time-series-metadata) | 觀測站、參數、時間序列及其單位、涵蓋時間可獨立查詢。 | 先讀來源及表間關係，再對時間欄設上下界。 |
| [NCBI PMC / Entrez](https://pmc.ncbi.nlm.nih.gov/tools/find-ncbi-records/) | 跨庫連結有來源、目標及連結類型，反向查找有對應關係。 | 保留 links 的方向與成對欄位。多對多以連接表建模。 |
| [ClinicalTrials.gov](https://www.clinicaltrials.gov/data-api/about-api/api-migration) | 可只取 NCTId，再依 ID 讀單筆研究。 | 先取主鍵清單，再用 match 查明細。 |
| [openFDA](https://open.fda.gov/apis/openfda-fields/) | 跨資料集有多種藥品識別碼，精確匹配也會有缺漏。 | 保留原識別碼及來源，避免僅依名稱自動合併。 |
| [USAspending](https://api.usaspending.gov/docs/endpoints) | 按機關、會計年度及支出分類提供不同彙總端點。 | 通用後端沿用唯讀 SQL 做分組，避免把特定產業報表寫死。 |

### 外鍵索引實測

以第 13 例試驗同時查郡與測站。SQLite 3.49.1 記憶體庫執行全部範例，插入一郡、一站及 10,000 筆觀測，sample_id 是 0 到 9999 的十進位字串，其他代碼固定。在 4,096 位元組分頁下，只有 (state, county, site) 索引時共 164 頁，另加 (state, county) 時 204 頁。此例少用 160 KiB，實際大小依內容而異。兩種等值查詢的 EXPLAIN QUERY PLAN 均顯示 SEARCH 並使用 aqs_location。這項測試沒有測量延遲。

### 查詢成本實測

本機 SQLite 記憶體表 10 萬筆，欄位為整數主鍵 id、固定文字 label（item）和 256 字元 notes。搜尋 item，取第 1 頁 25 筆。計時包含 server.table 及 JSON 編碼，排除 HTTP。各預熱一次，再取五次中位數。

| 模式 | JSON 位元組 | 毫秒 |
| --- | ---: | ---: |
| 全欄與精確總數 | 6,824 | 126.97 |
| 僅 id 與精確總數 | 158 | 125.08 |
| 僅 id 與 has_more | 159 | 0.94 |

只選欄位主要減少傳輸量。這個案例每列都命中，略過總數後只需找出前 26 筆。稀疏命中、深頁 OFFSET 或無索引排序仍可能讀取整表。這些數字不代表磁碟資料庫或網路延遲。詳見[請求範例](../README.md#後端查表與資料字典)。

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
