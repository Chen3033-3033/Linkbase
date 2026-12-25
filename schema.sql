-- SQLite 連線各自啟用外鍵。建表採單一交易，重複執行不會刪除既有資料。
PRAGMA foreign_keys = ON;
BEGIN;

CREATE TABLE "匯入批次" (
    "批次編號" INTEGER PRIMARY KEY,
    "匯入時間UTC" TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE "來源檔案" (
    "檔案編號" INTEGER PRIMARY KEY,
    "批次編號" INTEGER NOT NULL REFERENCES "匯入批次" ("批次編號"),
    "相對路徑" TEXT NOT NULL CHECK (length("相對路徑") > 0),
    UNIQUE ("批次編號", "相對路徑")
) STRICT;

-- 匯入筆數保留當時的紀錄，不隨後續的新增或刪除變動。
CREATE TABLE "資料表來源" (
    "資料表名" TEXT PRIMARY KEY COLLATE NOCASE CHECK (length("資料表名") > 0),
    "檔案編號" INTEGER NOT NULL REFERENCES "來源檔案" ("檔案編號"),
    "工作表" TEXT NOT NULL DEFAULT '',
    "匯入筆數" INTEGER NOT NULL CHECK ("匯入筆數" >= 0),
    UNIQUE ("檔案編號", "工作表")
) STRICT;

CREATE VIEW "匯入清單" AS
SELECT b."批次編號", b."匯入時間UTC", f."相對路徑", NULLIF(s."工作表", '') AS "工作表",
       s."資料表名", s."匯入筆數"
FROM "匯入批次" AS b
JOIN "來源檔案" AS f ON f."批次編號" = b."批次編號"
JOIN "資料表來源" AS s ON s."檔案編號" = f."檔案編號";

-- 從現有資料表定義直接讀取欄位、主鍵和外鍵。
CREATE VIEW "欄位清單" AS
SELECT t.name AS "資料表名", c.cid + 1 AS "欄位順序", c.name AS "欄位名",
       c.type AS "型別", c.pk AS "主鍵順序", (c."notnull" OR c.pk > 0) AS "必填"
FROM sqlite_schema AS t JOIN pragma_table_info(t.name) AS c
WHERE t.type = 'table' AND t.name NOT GLOB 'sqlite_*';

CREATE VIEW "外鍵關聯" AS
SELECT t.name AS "子表", k.id AS "外鍵編號", k.seq + 1 AS "欄位順序",
       k."from" AS "子表欄位", k."table" AS "父表", k."to" AS "父表欄位"
FROM sqlite_schema AS t JOIN pragma_foreign_key_list(t.name) AS k
WHERE t.type = 'table' AND t.name NOT GLOB 'sqlite_*';

COMMIT;
