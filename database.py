"""建立、匯入與檢查本機 SQLite 資料庫。"""

import argparse
import csv
import json
import math
import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError


ROOT = Path(__file__).resolve().parent
SCHEMA = ROOT / "schema.sql"
EXAMPLE = ROOT / "範例"
MAX_SOURCE_BYTES = 128 * 1024 * 1024
TABLE_OPTIONS = ("sheet", "types", "foreign_keys", "rename", "delimiter")


def quote(name):
    if not isinstance(name, str) or not name.strip() or "\0" in name:
        raise ValueError(f"表名或欄位名稱無效：{name!r}")
    return '"' + name.replace('"', '""') + '"'


def names(items):
    if not isinstance(items, list) or not items:
        raise ValueError("欄位清單必須是非空陣列")
    result = ", ".join(map(quote, items))
    if len(set(items)) != len(items):
        raise ValueError(f"欄位重複：{result}")
    return result


def check_fields(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() <= set(required) | set(optional):
        raise ValueError(f"設定格式有誤，必要項目 {required}，可選項目 {optional}")


def excel_rows(sheet, *, collect=False):
    # Excel 可省略列尾的空儲存格。欄數依標題列決定，超出的儲存格仍交由匯入程序檢查。
    sheet.reset_dimensions()
    width = None
    for row in sheet.rows:
        if width is None:
            width = len(row)
        values = []
        for cell in row:
            value = cell.value
            if cell.data_type in ("f", "e"):
                value = ValueError(f"{sheet.title}!{cell.coordinate} 含公式或錯誤，請先確認並貼上值")
            elif isinstance(value, timedelta):
                value = ValueError(f"{sheet.title}!{cell.coordinate} 是累計時間，請先轉為文字或換算為數值")
            elif isinstance(value, (date, time)):
                value = value.isoformat()
            if isinstance(value, ValueError) and (not collect or cell.row == 1):
                raise value
            values.append(value)
        values.extend([None] * (width - len(values)))
        yield values


@contextmanager
def open_excel(path):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError("讀取 .xlsx 需要 openpyxl") from exc
    try:
        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_SOURCE_BYTES:
                raise ValueError(f"{path.name} 解壓後超過 128 MiB")
        # 預覽或匯入中途停止時，串流讀取器仍可能持有工作表。先關閉底層檔案再清理暫存目錄。
        with path.open("rb") as stream, closing(load_workbook(stream, read_only=True, keep_links=False)) as workbook:
            yield workbook
    except (BadZipFile, SyntaxError, ZlibError, KeyError, IndexError, EOFError, RuntimeError) as exc:
        raise ValueError(f"無法讀取 {path.name}，請確認為未加密且未損壞的 XLSX 檔") from exc


@contextmanager
def source(path, sheet, delimiter=None, *, collect=False):
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError(f"{path.name} 超過單檔 128 MiB 限制")
    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv") and sheet is None:
        if delimiter is None:
            delimiter = "\t" if suffix == ".tsv" else ","
        if not isinstance(delimiter, str) or len(delimiter) != 1 or delimiter in '\0\r\n"':
            raise ValueError("delimiter 須為單一分隔字元，不可使用換行、雙引號或空字元")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield csv.reader(stream, delimiter=delimiter, strict=True)
    elif suffix == ".xlsx" and isinstance(sheet, str) and sheet and delimiter is None:
        with open_excel(path) as workbook:
            if sheet not in {s.title for s in workbook.worksheets}:
                raise ValueError(f"{path.name} 沒有工作表 {sheet}")
            yield excel_rows(workbook[sheet], collect=collect)
    else:
        raise ValueError("請使用 UTF-8 CSV、TSV，或用 sheet 指定 .xlsx 的工作表。只有文字檔可指定 delimiter")


def inspect_file(path, sheet=None, delimiter=None):
    method = "manual" if delimiter is not None else None
    if delimiter is None and path.suffix.lower() == ".tsv":
        delimiter, method = "\t", "tsv"
    if delimiter is None and path.suffix.lower() == ".csv":
        # 只用標題列推測，避免後面有缺欄的資料干擾分隔符號判定。
        with path.open(encoding="utf-8-sig") as stream:
            header = stream.readline(4096)
        try:
            delimiter = csv.Sniffer().sniff(header, delimiters=",;\t|").delimiter
            method = "sniffer"
        except csv.Error:
            delimiter, method = ",", "fallback"

    with source(path, sheet, delimiter) as rows:
        columns = next(rows, None)
        names(columns)
        nulls = dict.fromkeys(columns, 0)
        sample = []
        count = 0
        for count, row in enumerate(rows, 1):
            if len(row) != len(columns):
                raise ValueError(f"{path.name} 第 {count} 筆資料預期 {len(columns)} 欄，讀到 {len(row)} 欄")
            for col, value in zip(columns, row):
                if value is None or value == "":
                    nulls[col] += 1
            if count <= 3:
                sample.append([None if v is None or v == "" else str(v) for v in row])
    return {
        "file": path.name, "sheet": sheet, "delimiter": delimiter, "delimiter_method": method,
        "columns": columns, "row_count": count, "null_counts": nulls, "sample": sample,
    }


def create_table(db, spec, headers):
    table = quote(spec["name"])
    # 同名的實體表會遮蔽欄位清單、外鍵查詢和 SQL 編輯器使用的 SQLite 表值函式。
    if spec["name"].lower() in {"pragma_table_info", "pragma_foreign_key_list", "pragma_function_list", "pragma_table_list"}:
        raise ValueError(f"{table} 與 SQLite 結構查詢名稱衝突，請更換表名")
    names(headers)
    primary = spec["primary_key"]
    primary_sql = names(primary)
    types = spec.get("types", {})
    if not isinstance(types, dict) or not set(types).issubset(headers):
        raise ValueError(f"{table} 的 types 含未知欄位或格式錯誤")
    if any(t not in ("TEXT", "INTEGER", "REAL") for t in types.values()):
        raise ValueError("型別限用 TEXT、INTEGER、REAL")
    keys = set(primary)
    constraints = [f"PRIMARY KEY ({primary_sql})"]
    indexes = {}
    relationships = set()
    foreign_keys = spec.get("foreign_keys", [])
    if not isinstance(foreign_keys, list):
        raise ValueError("foreign_keys 必須是陣列")
    for fk in foreign_keys:
        check_fields(fk, ("columns", "table", "references"))
        cols, parent, refs = fk["columns"], fk["table"], fk["references"]
        columns_sql, refs_sql = names(cols), names(refs)
        quote(parent)
        # SQLite 對表名採 ASCII 大小寫不敏感。外鍵與導覽一律使用實際表名。
        registered = db.execute("SELECT 資料表名 FROM 資料表來源 WHERE 資料表名 = ?", (parent,)).fetchone()
        if not registered:
            raise ValueError(f"{table} 請先匯入父表「{parent}」")
        parent = registered[0]
        parent_sql = quote(parent)
        parent_pk = db.execute(
            "SELECT name, type FROM pragma_table_info(?) WHERE pk > 0 ORDER BY pk", (parent,)
        ).fetchall()
        if refs != [name for name, _ in parent_pk] or len(cols) != len(refs):
            raise ValueError(f"{table} 請先建立父表 {parent_sql}，並依序對應完整主鍵")
        if [types.get(c, "TEXT") for c in cols] != [t for _, t in parent_pk]:
            raise ValueError(f"{table} 與 {parent_sql} 的關聯欄位型別不符")
        pair = (parent, tuple(cols))
        if pair in relationships:
            raise ValueError(f"{table} 的外鍵 ({columns_sql}) 重複參照 {parent_sql}")
        relationships.add(pair)
        keys.update(cols)
        constraints.append(f"FOREIGN KEY ({columns_sql}) REFERENCES {parent_sql} ({refs_sql})")
        if cols != primary[:len(cols)]:
            indexes[tuple(cols)] = columns_sql
    if not keys.issubset(headers):
        raise ValueError(f"{table} 缺少鍵值欄位 {keys.difference(headers)}")
    fields = []
    for col in headers:
        name = quote(col)
        if col in keys and types.get(col) == "REAL":
            raise ValueError(f"{table} 的鍵值 {name} 不可使用實數，請改用文字或整數以免精度損失")
        required = f" NOT NULL CHECK (length(trim({name})) > 0)" if col in keys else ""
        fields.append(f"{name} {types.get(col, 'TEXT')}{required}")
    # INTEGER 主鍵也要使用來源值，避免 SQLite 為空值自動配號。
    db.execute(f"CREATE TABLE {table} ({', '.join(fields + constraints)}) STRICT, WITHOUT ROWID")
    # 較長索引可支援相同順序的前綴等值查詢，不重建短索引。
    prefixes = {cols[:i] for cols in indexes for i in range(1, len(cols))}
    return keys, [sql for cols, sql in indexes.items() if cols not in prefixes]


REPORT_LIMIT = 100


def load_rows(db, spec, rows, report):
    headers = next(rows, None)
    if "rename" in spec:
        names(headers)
        mapping = spec["rename"]
        if not isinstance(mapping, dict) or not mapping.keys() <= set(headers):
            raise ValueError(f"「{spec['name']}」的 rename 必須以現有欄名對應新欄名")
        headers = [mapping.get(name, name) for name in headers]
    keys, indexes = create_table(db, spec, headers)
    table = quote(spec["name"])
    accepted = insert_rows(db, table, headers, keys, spec, rows, report)
    # 保留逐列主鍵及外鍵檢查，在同一交易內一次建完次級索引。
    for i, cols in enumerate(indexes, 1):
        index = quote(f"fk_{spec['name']}_{i}")
        db.execute(f"CREATE INDEX {index} ON {table} ({cols})")
    return accepted


def insert_rows(db, table, headers, keys, spec, rows, report):
    types = [spec.get("types", {}).get(col, "TEXT") for col in headers]
    sql = f"INSERT INTO {table} VALUES ({', '.join('?' for _ in headers)})"
    count = rejected = 0
    for count, row in enumerate(rows, 1):
        column = None
        try:
            if len(row) != len(headers):
                raise ValueError(f"預期 {len(headers)} 欄，讀到 {len(row)} 欄")
            values = [None if v == "" else v for v in row]
            for i, (col, value, kind) in enumerate(zip(headers, values, types)):
                column = col
                if isinstance(value, ValueError):
                    raise value
                if value is None:
                    if col in keys:
                        raise ValueError(f"{col} 的鍵值不可為空")
                    continue
                if kind == "TEXT":
                    # 與預覽相同，避免 Excel 布林值由 SQLite 轉成「1」或「0」。
                    if not isinstance(value, str):
                        values[i] = str(value)
                    elif col in keys and not value.strip():
                        raise ValueError(f"{col} 的鍵值不可全為空白")
                    continue
                if kind == "REAL":
                    try:
                        finite = math.isfinite(float(value))
                    except ValueError as exc:
                        raise ValueError(f"{col} 需要數值") from exc
                    if not finite:
                        raise ValueError(f"{col} 不是有限數值")
                if kind == "INTEGER" and isinstance(value, str):
                    if not value.removeprefix("-").isdecimal():
                        raise ValueError(f"{col} 需要十進位整數")
            column = None
            db.execute(sql, values)
        except (sqlite3.IntegrityError, ValueError, OverflowError) as exc:
            if report is None:
                raise ValueError(f"{table} 第 {count} 筆資料匯入失敗：{exc}") from exc
            rejected += 1
            if len(report["errors"]) < REPORT_LIMIT:
                report["errors"].append({"table": spec["name"], "file": spec["file"],
                                         "record": count, "column": column, "message": str(exc)})
    if report is not None:
        report["error_count"] += rejected
        report["tables"].append({"table": spec["name"], "file": spec["file"],
                                 "rows": count, "error_count": rejected})
    return count - rejected


def import_batch(db, config):
    return _run_batch(db, config, None)


def validate_batch(config):
    # 只在獨立的記憶體庫跳過錯列，保證正式匯入維持整批交易。
    report = {"tables": [], "error_count": 0, "errors": []}
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        _run_batch(db, config, report)
        report["groups"] = table_groups(db)
    report["ok"] = report["error_count"] == 0
    report["truncated"] = report["error_count"] > len(report["errors"])
    return report


def _run_batch(db, config, report):
    plan = json.loads(config.read_text(encoding="utf-8-sig"))
    check_fields(plan, ("tables",))
    if not isinstance(plan["tables"], list) or not plan["tables"]:
        raise ValueError("tables 必須列出要建立的資料表")
    base = config.resolve().parent
    file_ids = {}
    db.execute("PRAGMA foreign_keys = ON")
    if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
        raise ValueError("無法啟用外鍵檢查，請先結束目前交易")
    # Python 呼叫端可能開啟自動提交。明確控制交易，不能提交呼叫端先前的變更。
    if db.in_transaction:
        raise ValueError("匯入前請先結束目前交易")
    db.execute("BEGIN")
    try:
        batch = db.execute("INSERT INTO 匯入批次 DEFAULT VALUES").lastrowid
        for spec in plan["tables"]:
            check_fields(spec, ("name", "file", "primary_key"), TABLE_OPTIONS)
            filename = spec["file"]
            if not isinstance(filename, str) or not filename or Path(filename).anchor:
                raise ValueError("file 必須是相對於設定檔的路徑")
            path = (base / filename).resolve()
            if not path.is_relative_to(base):
                raise ValueError("來源檔必須位於設定檔目錄或其子目錄")
            if path not in file_ids:
                file_ids[path] = db.execute(
                    "INSERT INTO 來源檔案 (批次編號, 相對路徑) VALUES (?, ?)",
                    (batch, path.relative_to(base).as_posix()),
                ).lastrowid
            with source(path, spec.get("sheet"), spec.get("delimiter"), collect=report is not None) as rows:
                count = load_rows(db, spec, rows, report)
            db.execute(
                "INSERT INTO 資料表來源 (資料表名, 檔案編號, 工作表, 匯入筆數) VALUES (?, ?, ?, ?)",
                (spec["name"], file_ids[path], spec.get("sheet", ""), count),
            )
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    return batch


def show(cursor):
    print(" | ".join(c[0] for c in cursor.description))
    for row in cursor:
        print(" | ".join("" if v is None else str(v) for v in row))


def table_groups(db) -> list[list[str]]:
    # 同一批次或檔案只代表共同來源。只沿匯入表間的實際外鍵尋找可互相 JOIN 的表。
    links = {name: set() for name, in db.execute("SELECT 資料表名 FROM 資料表來源")}
    for child, parent in db.execute("""
        SELECT c.資料表名, p.資料表名 FROM 外鍵關聯 AS k
        JOIN 資料表來源 AS c ON c.資料表名 = k.子表
        JOIN 資料表來源 AS p ON p.資料表名 = k.父表
    """):
        links[child].add(parent)
        links[parent].add(child)

    groups = []
    remaining = set(links)
    for name in sorted(links):
        if name not in remaining:
            continue
        group = []
        pending = {name}
        while pending:
            table = pending.pop()
            remaining.remove(table)
            group.append(table)
            pending.update(links[table] & remaining)
        groups.append(sorted(group))
    return groups


def catalog(db, *, counts=False):
    """建立與 HTTP schema 共用的結構目錄，預設不掃描資料筆數。"""
    imports = {
        name: dict(batch=batch, imported_at=stamp, file=file, sheet=sheet, rows=rows)
        for name, batch, stamp, file, sheet, rows in db.execute(
            "SELECT 資料表名, 批次編號, 匯入時間UTC, 相對路徑, 工作表, 匯入筆數 FROM 匯入清單"
        )
    }
    groups = table_groups(db)
    data = {name for group in groups for name in group}
    tables = []
    for name, kind in db.execute("""
        SELECT name, type FROM sqlite_schema
        WHERE type IN ('table', 'view') AND name NOT GLOB 'sqlite_*'
          AND name NOT IN (SELECT name FROM pragma_table_list
                            WHERE schema='main' AND type IN ('virtual','shadow') AND name GLOB 'lb_fts_*')
        ORDER BY name
    """):
        columns = [
            dict(name=col, type=typ, pk=pk, required=bool(required or pk))
            for col, typ, pk, required in db.execute(
                'SELECT name, type, pk, "notnull" FROM pragma_table_info(?)', (name,)
            )
        ]
        count = db.execute(f"SELECT count(*) FROM {quote(name)}").fetchone()[0] if counts else None
        if kind == "table":
            kind = "data" if name in data else "meta"
        tables.append(dict(name=name, count=count, columns=columns, kind=kind, source=imports.get(name)))

    return dict(tables=tables, links=foreign_links(db), groups=groups)


def foreign_links(db):
    links = {}
    for child, number, col, parent, ref in db.execute("""
        SELECT k.子表, k.外鍵編號, k.子表欄位, COALESCE(p.name, k.父表), k.父表欄位
        FROM 外鍵關聯 AS k
        LEFT JOIN sqlite_schema AS p ON p.type = 'table' AND p.name = k.父表 COLLATE NOCASE
        ORDER BY k.子表, k.外鍵編號, k.欄位順序
    """):
        link = links.setdefault((child, number), dict(child=child, parent=parent, columns=[], references=[]))
        link["columns"].append(col)
        link["references"].append(ref)

    return list(links.values())


def show_groups(groups):
    if not groups:
        print("尚無匯入表，無法驗證原始資料之間的關聯。")
        return
    count = sum(map(len, groups))
    print(f"匯入表共 {count} 張，依外鍵分為 {len(groups)} 組：" + " ｜ ".join("、".join(g) for g in groups))
    if len(groups) > 1:
        print("注意：不同組之間沒有外鍵路徑。請核對是否缺少關聯欄位或中介表。")
    elif count == 1:
        print("只有一張匯入表，尚無跨表關聯。")


def integrity_issue(db):
    status = db.execute("PRAGMA integrity_check(1)").fetchone()[0]
    if status != "ok":
        return f"完整性檢查失敗：{status}"
    orphan = db.execute("PRAGMA foreign_key_check").fetchone()
    if orphan:
        return f"「{orphan[0]}」有外鍵無法對應到「{orphan[2]}」。"
    return None


def backup(db, destination, *, announce=True):
    def stop_if_locked(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise ValueError("資料庫正忙，請等寫入完成後再備份")

    # 暫存檔與目的地位於同一磁碟，驗證完成後才建立新檔名，絕不覆寫舊檔。
    with TemporaryDirectory(dir=destination.parent) as folder:
        snapshot = Path(folder) / "snapshot.sqlite3"
        with closing(sqlite3.connect(snapshot)) as target:
            db.backup(target, progress=stop_if_locked)
            problem = integrity_issue(target)
            if problem:
                raise ValueError(problem)
            target.execute("SELECT * FROM 匯入清單 LIMIT 0")
        size = snapshot.stat().st_size
        try:
            os.link(snapshot, destination)
        except FileExistsError as exc:
            raise ValueError(f"「{destination}」已存在，請指定新檔名") from exc
    if announce:
        print(f"備份驗證完成　{destination.absolute()}　{size:,} bytes　{datetime.now().astimezone().isoformat(timespec='seconds')}")


def install_models(db):
    """Install the bundled DDL and register its tables in one transaction."""
    if db.in_transaction:
        raise ValueError("安裝前請先結束目前交易")
    script = (ROOT / "research" / "us-models.sql").read_text(encoding="utf-8")
    # 在核心交易中執行模型定義，讓登錄與建表一併提交。
    _, start, definitions = script.partition("\nBEGIN;\n")
    body, end, tail = definitions.rpartition("\nCOMMIT;")
    if not start or not end or tail.strip():
        raise ValueError("模型 SQL 需要完整交易")
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("BEGIN IMMEDIATE")
    try:
        before = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        statement = ""
        for line in body.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ""
        if statement.strip():
            raise ValueError("模型 SQL 不完整")
        batch = db.execute("INSERT INTO 匯入批次 DEFAULT VALUES").lastrowid
        file_id = db.execute("INSERT INTO 來源檔案 (批次編號, 相對路徑) VALUES (?, ?)",
                             (batch, "research/us-models.sql")).lastrowid
        # 只登錄本次 DDL 新建的表，保留其他工具建立的表。
        tables = [row[0] for row in db.execute("""
            SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name
        """) if row[0] not in before]
        db.executemany("INSERT INTO 資料表來源 VALUES (?, ?, ?, 0)",
                       ((name, file_id, name) for name in tables))
        db.execute("COMMIT")
        return tables
    except BaseException:
        db.rollback()
        raise


def history_dir(path):
    return path.with_name(path.name + ".history")


def snapshot(path):
    folder = history_dir(path)
    folder.mkdir(exist_ok=True)
    output = folder / datetime.now().strftime("%Y%m%d-%H%M%S-%f.sqlite3")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as reader:
        backup(reader, output, announce=False)
    return output


def data_columns(db, name):
    quote(name)
    if not db.execute("SELECT 1 FROM 資料表來源 WHERE 資料表名 = ? COLLATE BINARY", (name,)).fetchone():
        raise ValueError(f"找不到已登錄資料表「{name}」")
    return db.execute("SELECT name, type, pk FROM pragma_table_info(?) ORDER BY cid", (name,)).fetchall()


def primary_columns(columns):
    return [col for col, _, pos in sorted(columns, key=lambda item: item[2]) if pos]


def version_changes(db, version, name):
    """Count additions, removals and value changes by the full primary key."""
    db.execute("ATTACH DATABASE ? AS previous", (version.resolve().as_uri() + "?mode=ro",))
    try:
        columns = data_columns(db, name)
        old = db.execute("SELECT name, type, pk FROM pragma_table_info(?, 'previous') ORDER BY cid",
                         (name,)).fetchall()
        if old != columns:
            raise ValueError("此版本缺少該表或欄位結構不同")
        pk = primary_columns(columns)
        table = quote(name)
        join = " AND ".join(f"a.{quote(c)} = b.{quote(c)}" for c in pk)
        changed = " OR ".join(f"a.{quote(c)} IS NOT b.{quote(c)}" for c, _, pos in columns if not pos)
        added, deleted, updated = db.execute(f"""
            SELECT (SELECT count(*) FROM main.{table} a
                    WHERE NOT EXISTS (SELECT 1 FROM previous.{table} b WHERE {join})),
                   (SELECT count(*) FROM previous.{table} b
                    WHERE NOT EXISTS (SELECT 1 FROM main.{table} a WHERE {join})),
                   (SELECT count(*) FROM main.{table} a JOIN previous.{table} b ON {join}
                    WHERE {changed or '0'})
        """).fetchone()
        return dict(added=added, deleted=deleted, updated=updated)
    finally:
        db.execute("DETACH DATABASE previous")


def merge(db, name, file, sheet=None, delimiter=None):
    """Stage a full-column delta, rejecting duplicate input keys before upserting."""
    if db.in_transaction:
        raise ValueError("更新前請先結束目前交易")
    db.execute("PRAGMA foreign_keys = ON")
    if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
        raise ValueError("無法啟用外鍵檢查")
    db.execute("BEGIN IMMEDIATE")
    try:
        columns = data_columns(db, name)
        types = {col: typ for col, typ, _ in columns}
        pk = primary_columns(columns)
        keys = set(pk) | {row[0] for row in db.execute(
            'SELECT "from" FROM pragma_foreign_key_list(?)', (name,))}
        with source(file, sheet, delimiter) as rows:
            fields = next(rows, None)
            projection = names(fields)
            if set(fields) != types.keys():
                raise ValueError("增量檔的欄名必須與資料表完整相符")
            definitions = ", ".join(f"{quote(col)} {types[col]}" for col in fields)
            db.execute(f"CREATE TEMP TABLE lb_delta ({definitions}, PRIMARY KEY ({names(pk)})) STRICT, WITHOUT ROWID")
            received = insert_rows(db, "temp.lb_delta", fields, keys, {"types": types}, rows, None)
        target = "main." + quote(name)
        changes = [quote(col) for col in fields if col not in pk]
        action = "NOTHING"
        if changes:
            assignments = ", ".join(f"{col}=excluded.{col}" for col in changes)
            changed = " OR ".join(f"original.{col} IS NOT excluded.{col}" for col in changes)
            action = f"UPDATE SET {assignments} WHERE {changed}"
        path = db.execute("PRAGMA database_list").fetchone()[2]
        if not path:
            raise ValueError("增量更新需要檔案資料庫以建立快照")
        version = snapshot(Path(path))
        db.execute(f"INSERT INTO {target} AS original ({projection}) SELECT * FROM temp.lb_delta "
                   f"WHERE true ON CONFLICT ({names(pk)}) DO {action}")
        affected = db.execute("SELECT changes()").fetchone()[0]
        db.execute("DROP TABLE temp.lb_delta")
        db.execute("COMMIT")
        return dict(received=received, changed=affected, snapshot=version.name)
    except BaseException:
        db.rollback()
        raise


def check(db):
    problem = integrity_issue(db)
    if problem:
        raise ValueError(problem)
    show(db.execute("SELECT 子表, 子表欄位, 父表, 父表欄位 FROM 外鍵關聯 ORDER BY 子表, 外鍵編號, 欄位順序"))
    show(db.execute("SELECT * FROM 匯入清單 ORDER BY 批次編號, 資料表名"))
    print("檔案完整性檢查通過，未發現違反既有外鍵的資料。")
    show_groups(table_groups(db))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "資料庫.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="檢視來源欄位、缺值和前三筆資料，不開啟資料庫")
    inspect.add_argument("file", type=Path)
    inspect.add_argument("--sheet", help="XLSX 工作表名稱")
    inspect.add_argument("--delimiter", help="指定分隔字元。CSV 推測失敗時預設逗號，TSV 預設 Tab")
    directory = commands.add_parser("catalog", help="以 JSON 匯出表、欄位、來源和關聯")
    directory.add_argument("--counts", action="store_true", help="另計算各表與檢視的目前筆數")
    init = commands.add_parser("init", help="建立全新資料庫")
    init.add_argument("--models", action="store_true", help="同時安裝 25 張內建模型表")
    commands.add_parser("models", help="安裝內建模型，遇到重名表整批撤回")
    infer = commands.add_parser("infer", help="比對 CSV、TSV、XLSX 的主鍵與外鍵並建立設定檔")
    infer.add_argument("files", type=Path, nargs="+")
    infer.add_argument("-o", "--output", required=True, type=Path)
    delta = commands.add_parser("merge", help="以主鍵新增或更新，先自動備份")
    delta.add_argument("table")
    delta.add_argument("file", type=Path)
    delta.add_argument("--sheet")
    delta.add_argument("--delimiter")
    commands.add_parser("history", help="列出本庫的歷史快照")
    commands.add_parser("snapshot", help="建立歷史快照")
    changes = commands.add_parser("changes", help="比較歷史版本與目前資料表")
    changes.add_argument("version")
    changes.add_argument("table")
    restore = commands.add_parser("restore", help="還原歷史版本至新檔")
    restore.add_argument("version")
    restore.add_argument("destination", type=Path)
    commands.add_parser("er", help="輸出 Mermaid 關聯圖")
    commands.add_parser("ask", help="中文唯讀查詢").add_argument("question")
    commands.add_parser("advise", help="用實際查詢計畫評估索引").add_argument("sql")
    commands.add_parser("index-text", help="建立 FTS5 全文索引").add_argument("table")
    find = commands.add_parser("search", help="搜尋文字欄位")
    find.add_argument("table")
    find.add_argument("term")
    commands.add_parser("check", help="檢查正式庫並列出關聯")
    commands.add_parser("backup", help="驗證快照並存成新檔，保留既有檔案").add_argument("destination", type=Path)
    commands.add_parser("query", help="以唯讀連線執行一個 SQL 查詢").add_argument("sql")
    commands.add_parser("demo", help="在記憶體中展示跨表查詢")
    validate = commands.add_parser("validate", help="試匯整批檔案並彙整錯列，不修改正式庫")
    validate.add_argument("config", type=Path)
    validate.add_argument("--json", action="store_true", help="輸出機器可讀的試匯報告")
    commands.add_parser("import", help="匯入一批新表").add_argument("config", type=Path)
    args = parser.parse_args()
    if args.command == "infer":
        from explore import infer
        if any(file.resolve().parent != args.output.resolve().parent for file in args.files):
            raise ValueError("來源檔與設定檔須在同一目錄")
        plan = infer(args.files)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(plan, out, ensure_ascii=False, indent=2)
        print("請核對候選鍵與關聯，再執行 validate 和 import。")
        return
    if args.command == "snapshot":
        print(snapshot(args.db))
        return
    if args.command in ("history", "restore", "changes"):
        folder = history_dir(args.db)
        versions = {p.name: p for p in folder.glob("*.sqlite3") if p.is_file()}
        if args.command == "history":
            print(json.dumps(sorted(versions, reverse=True)))
        else:
            if args.version not in versions:
                raise ValueError("找不到指定版本")
            version = versions[args.version]
            selected = version if args.command == "restore" else args.db
            with closing(sqlite3.connect(selected.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                if args.command == "restore":
                    backup(db, args.destination)
                else:
                    print(json.dumps(version_changes(db, version, args.table)))
        return
    if args.command == "inspect":
        report = inspect_file(args.file, args.sheet, args.delimiter)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    if args.command == "validate":
        report = validate_batch(args.config)
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            print("記憶體試跑，不寫入正式庫。")
            for item in report["tables"]:
                print(f"{item['table']} 共 {item['rows']} 筆，錯誤 {item['error_count']} 筆")
            for item in report["errors"]:
                print(f"{item['file']}（{item['table']}）第 {item['record']} 筆：{item['message']}", file=sys.stderr)
            if report["truncated"]:
                print(f"共 {report['error_count']} 筆錯誤，只列出前 {REPORT_LIMIT} 筆。")
            show_groups(report["groups"])
        if not report["ok"]:
            sys.exit(1)
        return
    if args.command == "init":
        with args.db.open("xb"):
            pass
    mode = "rw" if args.command in ("import", "init", "models", "merge", "index-text") else "ro"
    temporary = args.command == "demo"
    target = ":memory:" if temporary else f"{args.db.resolve().as_uri()}?mode={mode}"
    with closing(sqlite3.connect(target, uri=True)) as db:
        if temporary or args.command == "init":
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
        if args.command == "models" or (args.command == "init" and args.models):
            print(json.dumps(install_models(db), ensure_ascii=False))
            return
        if args.command == "merge":
            print(json.dumps(merge(db, args.table, args.file, args.sheet, args.delimiter), ensure_ascii=False))
            return
        if args.command in ("er", "ask", "advise", "index-text", "search"):
            import explore
            if args.command == "index-text":
                explore.index_text(db, args.table)
                print("已建立全文索引")
                return
            if args.command == "advise":
                print(json.dumps(explore.advise(db, args.sql), ensure_ascii=False, indent=2))
                return
            db.execute("BEGIN")
            if args.command == "er":
                print(explore.diagram(db))
            elif args.command == "ask":
                sql, params = explore.question_sql(db, args.question)
                print(sql, params)
                show(db.execute(sql, params))
            else:
                show(explore.search(db, args.table, args.term))
            return
        if args.command == "catalog":
            db.execute("BEGIN")
            print(json.dumps(catalog(db, counts=args.counts), ensure_ascii=False, indent=2))
            return
        if args.command == "backup":
            backup(db, args.destination)
            return
        if args.command == "query":
            db.execute("PRAGMA query_only = ON")
            cursor = db.execute(args.sql)
            if cursor.description is None:
                raise ValueError("請輸入會傳回資料欄位的 SELECT 查詢")
            show(cursor)
            return
        if temporary:
            print("記憶體試跑，結束後自動釋放，不寫入正式庫。")
            print("以下使用虛構資料。")
            import_batch(db, EXAMPLE / "設定.json")
            show(db.execute((EXAMPLE / "查詢.sql").read_text(encoding="utf-8")))
        elif args.command == "import":
            batch = import_batch(db, args.config)
            print(f"批次 {batch} 已提交")
            show(db.execute("SELECT * FROM 匯入清單 WHERE 批次編號 = ?", (batch,)))
            show_groups(table_groups(db))
            return
        else:
            print(args.db.resolve())
        check(db)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, OverflowError, csv.Error, BadZipFile, sqlite3.Error) as error:
        sys.exit(f"錯誤：{error}")
