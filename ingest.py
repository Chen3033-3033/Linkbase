"""本機網頁匯入流程。預覽唯讀，確認後沿用命令列的單批交易。"""

import base64
import csv
import json
import sqlite3
import string
from contextlib import closing, nullcontext
from graphlib import CycleError, TopologicalSorter
from itertools import islice
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from time import monotonic

import database


def save_files(files, folder):
    if not isinstance(files, list) or not files:
        raise ValueError("請選取至少一個檔案")
    paths = {}
    for upload in files:
        database.check_fields(upload, ("name", "data"))
        name, data = upload["name"], upload["data"]
        if (not isinstance(name, str) or PureWindowsPath(name).name != name
                or PureWindowsPath(name).is_reserved() or any(c in name for c in ':\0<>?"*|')
                or Path(name).suffix.lower() not in (".csv", ".tsv", ".xlsx")):
            raise ValueError("請只提供 CSV、TSV 或 XLSX 檔名，不含路徑或特殊符號")
        if not isinstance(data, str):
            raise ValueError(f"{name} 缺少檔案內容")
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError as exc:
            raise ValueError(f"{name} 不是有效的 Base64 檔案內容") from exc
        path = folder / name
        try:
            with path.open("xb") as stream:
                stream.write(raw)
        except FileExistsError as exc:
            raise ValueError(f"不同來源的檔案名稱相同：{name}，請先重新命名") from exc
        paths[name] = path
    return paths


def sample(rows):
    columns = next(rows, None)
    if not columns:
        raise ValueError("找不到標題列，請確認第一列有欄位名稱")
    database.names(columns)
    values = []
    for row in islice(rows, 3):
        if len(row) != len(columns):
            raise ValueError(f"第 {len(values) + 1} 筆有 {len(row)} 欄，預期 {len(columns)} 欄")
        # 預覽一律顯示文字，避免瀏覽器把長整數識別碼四捨五入。
        values.append([None if value is None else str(value) for value in row])
    return {"columns": columns, "rows": values}


def preview_file(path):
    if path.suffix.lower() in (".csv", ".tsv"):
        with database.source(path, None) as rows:
            return [{"file": path.name, **sample(rows)}]
    result = []
    with database.open_excel(path) as workbook:
        for sheet in workbook.worksheets:
            entry = {"file": path.name, "sheet": sheet.title}
            try:
                entry.update(sample(database.excel_rows(sheet)))
            except ValueError as exc:
                # 空白工作表或含公式的工作表不應妨礙選用其他工作表。
                entry["error"] = str(exc)
            result.append(entry)
    if not result:
        raise ValueError(f"{path.name} 找不到可讀取的工作表")
    return result


def imported_tables(db):
    tables = {}
    for name, column, kind in db.execute("""
        SELECT s.資料表名, c.欄位名, c.型別 FROM 資料表來源 AS s
        JOIN 欄位清單 AS c ON c.資料表名 = s.資料表名
        WHERE c.主鍵順序 > 0 ORDER BY s.資料表名, c.主鍵順序
    """):
        item = tables.setdefault(name, {"name": name, "primary_key": [], "types": {}})
        item["primary_key"].append(column)
        item["types"][column] = kind
    return tables


def ordered_tables(tables, paths, existing):
    if not isinstance(tables, list) or not tables:
        raise ValueError("請至少選擇一張資料表")
    selected = {}
    # 同步 SQLite NOCASE 的 ASCII 表名比對，保留設定中實際使用的表名。
    fold = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)
    by_name = {name.translate(fold): name for name in existing}
    sources = set()
    for spec in tables:
        database.check_fields(spec, ("file", "name", "primary_key"), database.TABLE_OPTIONS)
        filename, name, sheet = spec["file"], spec["name"], spec.get("sheet")
        if not isinstance(filename, str) or filename not in paths:
            raise ValueError("請選擇本次上傳的檔案")
        if paths[filename].suffix.lower() == ".xlsx":
            if not isinstance(sheet, str) or not sheet:
                raise ValueError(f"{filename} 請指定工作表")
        elif "sheet" in spec:
            raise ValueError("CSV 和 TSV 沒有工作表")
        if (filename, sheet) in sources:
            raise ValueError("同一份檔案或工作表不能重複匯入")
        sources.add((filename, sheet))
        database.quote(name)
        if name.translate(fold) in by_name:
            raise ValueError(f"資料表「{name}」已存在或名稱重複，請更名")
        selected[name] = spec
        by_name[name.translate(fold)] = name

    dependencies = {}
    for name, spec in selected.items():
        keys = spec.get("foreign_keys", [])
        if not isinstance(keys, list):
            raise ValueError("外鍵設定必須是清單")
        dependencies[name] = []
        for key in keys:
            database.check_fields(key, ("columns", "table", "references"))
            parent = key["table"]
            database.quote(parent)
            parent = by_name.get(parent.translate(fold))
            if parent in selected:
                dependencies[name].append(parent)
            elif parent not in existing:
                raise ValueError(f"「{name}」只能關聯本批次或先前匯入的資料表")
    try:
        return [selected[name] for name in TopologicalSorter(dependencies).static_order()]
    except CycleError as exc:
        raise ValueError("外鍵形成循環，請調整關聯：" + " → ".join(exc.args[1])) from exc


def handle(action, payload, target):
    mode = "ro"
    if action == "infer":
        database.check_fields(payload, ("files",))
        target = None
    elif action == "merge":
        database.check_fields(payload, ("files", "table", "confirm"), ("sheet", "delimiter"))
        if target is None or payload["confirm"] is not True:
            raise ValueError("請指定正式資料庫並確認更新")
        mode = "rw"
    elif action == "preview":
        database.check_fields(payload, ("files",))
    elif action == "validate":
        database.check_fields(payload, ("files", "tables"))
        target = None
    elif action == "import":
        if target is None:
            raise ValueError("匯入時請用 --db 指定已初始化的地端資料庫")
        database.check_fields(payload, ("files", "tables", "confirm"))
        if payload["confirm"] is not True:
            raise ValueError("請先確認要匯入正式資料庫")
        mode = "rw"
    else:
        raise ValueError("不支援的匯入操作")

    try:
        connection = closing(sqlite3.connect(f"{target.as_uri()}?mode={mode}", uri=True)) if target else nullcontext()
        with connection as db, TemporaryDirectory() as tmp:
            paths = save_files(payload["files"], Path(tmp))
            if action == "infer":
                from explore import infer
                return infer(list(paths.values()), deadline=monotonic() + 30)
            if action == "merge":
                if len(paths) != 1:
                    raise ValueError("每次更新一個檔案")
                return database.merge(db, payload["table"], next(iter(paths.values())),
                                      payload.get("sheet"), payload.get("delimiter"))
            existing = imported_tables(db) if db else {}
            if action == "preview":
                sheets = [sheet for path in paths.values() for sheet in preview_file(path)]
                return {"sheets": sheets, "existing": list(existing.values())}
            plan = ordered_tables(payload["tables"], paths, existing)
            config = Path(tmp) / "設定.json"
            config.write_text(json.dumps({"tables": plan}), encoding="utf-8")
            if action == "validate":
                return database.validate_batch(config)
            return {"batch": database.import_batch(db, config)}
    except UnicodeDecodeError as exc:
        raise ValueError("無法以 UTF-8 讀取，請使用 UTF-8 文字檔") from exc
    except csv.Error as exc:
        raise ValueError(f"CSV 格式錯誤：{exc}") from exc
    except OSError as exc:
        raise ValueError(f"暫存匯入檔案失敗：{exc.strerror}") from exc
