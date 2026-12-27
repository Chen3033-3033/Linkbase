"""在本機執行 Linkbase SQLite API，可選用網頁介面。"""

import argparse
import json
import re
import sqlite3
import sys
import webbrowser
from datetime import datetime
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic

from database import backup, history_dir, install_models, snapshot, version_changes
from database import (EXAMPLE, ROOT, SCHEMA, catalog, check_fields, foreign_links, import_batch,
                      integrity_issue, names, quote, table_groups)
from ingest import handle
import explore


FILES = {"main": ROOT / "資料庫.sqlite3", "study": ROOT / "研究" / "跨國案例.sqlite3"}
WEB = {"index.html", "app.js", "style.css", "import.js", "import.css", "graph.js", "graph.css", "desk.css", "desk.js"}
MIME = {"html": "text/html", "js": "text/javascript", "css": "text/css"}
MIB = 1024 * 1024
MAX_ROWS = 500
MAX_RESULT = 4 * MIB
QUERY_SECONDS = 3
HEALTH_SECONDS = 45


def schema(db, payload):
    check_fields(payload, ("db",), ("counts",))
    counts = payload.get("counts", True)
    if not isinstance(counts, bool):
        raise ValueError("counts 須為布林值。")
    return catalog(db, counts=counts)


def health(db, payload):
    check_fields(payload, ("db",))
    # 全檔檢查與關聯統計只在使用者開啟「資料檢查」時執行。
    deadline = monotonic() + HEALTH_SECONDS
    db.set_progress_handler(lambda: monotonic() >= deadline, 1000)
    issue = integrity_issue(db)
    groups = table_groups(db)
    imported = {name for group in groups for name in group}
    coverage = []
    if not issue:
        for link in foreign_links(db):
            if link["child"] not in imported or link["parent"] not in imported:
                continue
            child, parent = quote(link["child"]), quote(link["parent"])
            condition = " AND ".join(
                f'p.{quote(ref)} = c.{quote(col)}'
                for ref, col in zip(link["references"], link["columns"])
            )
            # 同一父鍵被引用多次仍只算一筆，複合鍵須同時吻合所有欄位。
            unused = f"NOT EXISTS (SELECT 1 FROM {child} AS c WHERE {condition})"
            total, missing = db.execute(
                f"SELECT COUNT(*), COUNT(*) FILTER (WHERE {unused}) FROM {parent} AS p"
            ).fetchone()
            coverage.append(dict(**link, total=total, unused=missing,
                                 sql=f"SELECT p.* FROM {parent} AS p WHERE {unused}"))
    return dict(issue=issue, groups=groups, coverage=coverage)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def invalid_constant(value):
    raise ValueError(f"JSON 不允許 {value}")


def cell(value):
    # 瀏覽器的 Number 無法精確表示全部 SQLite 64 位元整數。
    if isinstance(value, int) and abs(value) >= 2**53:
        return str(value)
    if isinstance(value, bytes):
        return f"X'{value.hex()}'"
    return value


def results(cursor, *, total=None, page_size=None):
    columns = [col[0] for col in cursor.description]
    rows = []
    used = len(encode(columns)) + 64  # JSON 物件鍵名與分隔符
    if used > MAX_RESULT:
        raise ValueError("欄位名稱超過 4 MiB，請縮短別名或減少查詢欄位。")
    for record in cursor:
        if page_size is not None and len(rows) == page_size:
            return dict(columns=columns, rows=rows, has_more=True)
        row = list(map(cell, record))
        used += len(encode(row)) + 1
        if len(rows) == MAX_ROWS or used > MAX_RESULT:
            if page_size is not None:
                raise ValueError("本頁超過 4 MiB，請減少每頁筆數或用 SQL 選取部分欄位。")
            return dict(columns=columns, rows=rows, truncated=True)
        rows.append(row)
    if total is not None:
        return dict(columns=columns, rows=rows, total=total)
    if page_size is not None:
        return dict(columns=columns, rows=rows, has_more=False)
    return dict(columns=columns, rows=rows, truncated=False)


def table(db, payload):
    check_fields(payload, ("db", "table"),
                 ("search", "sort", "desc", "page", "size", "match", "fields", "filters", "include_total"))
    include_total = payload.get("include_total", True)
    if not isinstance(include_total, bool):
        raise ValueError("include_total 須為布林值。")
    name = payload["table"]
    match = payload.get("match", {})
    search, sort, desc = payload.get("search", ""), payload.get("sort", ""), payload.get("desc", False)
    page, size = payload.get("page", 1), payload.get("size", 25)
    if type(page) is not int or page < 1 or type(size) is not int or not 1 <= size <= 200:
        raise ValueError("頁碼須從 1 開始，每頁可顯示 1 到 200 筆。")
    if not isinstance(search, str) or not isinstance(sort, str) or not isinstance(desc, bool):
        raise ValueError("搜尋文字或排序格式不正確。")
    if not isinstance(name, str) or not db.execute("""
        SELECT 1 FROM sqlite_schema WHERE name = ? AND type IN ('table','view')
        AND name NOT GLOB 'sqlite_*'
    """, (name,)).fetchone():
        raise ValueError("找不到指定的資料表或檢視表。")
    fields = dict(db.execute("SELECT name, pk FROM pragma_table_info(?)", (name,)))
    projection = "*"
    if "fields" in payload:
        projection = names(payload["fields"])
        if not set(payload["fields"]) <= fields.keys():
            raise ValueError("找不到指定的輸出欄位。")
    if sort and sort not in fields:
        raise ValueError("找不到指定的排序欄位。")
    if not isinstance(match, dict) or not match.keys() <= fields.keys():
        raise ValueError("關聯條件須使用此表的欄位名稱。")
    source = f"FROM {quote(name)}"
    conditions, params = [], []
    if search:
        terms = " OR ".join(
            f"instr(lower(CAST({quote(col)} AS TEXT)), lower(?1)) > 0" for col in fields
        )
        conditions.append(f"({terms})")
        params.append(search)
    for col, value in match.items():
        if value is not None and type(value) not in (str, int, float):
            raise ValueError("關聯欄位只接受文字、數值或 NULL。")
        conditions.append(f"{quote(col)} IS ?")
        params.append(value)
    filters = payload.get("filters", [])
    if not isinstance(filters, list):
        raise ValueError("filters 須為陣列。")
    operators = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
    for item in filters:
        check_fields(item, ("field", "op", "value"))
        col, op, value = item["field"], item["op"], item["value"]
        if not isinstance(col, str) or col not in fields or not isinstance(op, str) or op not in operators:
            raise ValueError("篩選欄位或比較方式無效。")
        if type(value) not in (str, int, float):
            raise ValueError("區間篩選只接受文字或數值。")
        conditions.append(f"{quote(col)} {operators[op]} ?")
        params.append(value)
    if conditions:
        source += " WHERE " + " AND ".join(conditions)
    total = db.execute(f"SELECT count(*) {source}", params).fetchone()[0] if include_total else None
    # 相同排序值的列再依完整主鍵排序，避免跨頁重複或遺漏。
    order = [quote(sort) + (" DESC" if desc else "")] if sort else []
    order.extend(quote(col) for col in sorted(fields, key=fields.get) if fields[col] and col != sort)
    if order:
        source += " ORDER BY " + ", ".join(order)
    offset = (page - 1) * size
    if include_total:
        offset = min(offset, total)
    limit = size if include_total else size + 1
    cursor = db.execute(f"SELECT {projection} {source} LIMIT ? OFFSET ?", (*params, limit, offset))
    return results(cursor, total=total, page_size=size)


def query(db, payload):
    check_fields(payload, ("db", "sql"))
    sql = payload["sql"]
    if not isinstance(sql, str) or not re.match(r"(?is)(?:\s|--[^\n]*|/\*.*?\*/)*+(select|with)\b", sql):
        raise ValueError("請輸入一段 SELECT 或 WITH 唯讀查詢。")

    functions = {name for name, in db.execute("SELECT name FROM pragma_function_list WHERE builtin")}
    functions.discard("load_extension")

    def authorize(action, arg1, arg2, database, source):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and arg2 in functions:
            return sqlite3.SQLITE_OK
        # 欄位清單、外鍵關聯兩個檢視表使用這兩項唯讀表值函式。
        if action == sqlite3.SQLITE_PRAGMA and arg1 in ("table_info", "foreign_key_list"):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    db.set_authorizer(authorize)
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_RESULT)
    deadline = monotonic() + QUERY_SECONDS
    db.set_progress_handler(lambda: monotonic() >= deadline, 1000)
    return results(db.execute(sql))


def ask(db, payload):
    check_fields(payload, ("db", "question"))
    sql, params = explore.question_sql(db, payload["question"])
    return dict(sql=sql, params=params, **results(db.execute(sql, params)))


def er(db, payload):
    check_fields(payload, ("db",))
    return {"mermaid": explore.diagram(db)}


def search(db, payload):
    check_fields(payload, ("db", "table", "term"))
    return results(explore.search(db, payload["table"], payload["term"]))


READERS = {"schema": schema, "table": table, "query": query, "health": health,
           "ask": ask, "er": er, "search": search}
UPLOADS = {"preview", "validate", "import", "infer", "merge"}


MANAGE = {"history", "snapshot", "restore", "changes", "index-text", "models"}


def manage(action, payload):
    if "main" not in FILES or payload.get("db") != "main":
        raise ValueError("請切換到我的資料庫")
    target = FILES["main"]
    required = ["db"]
    if action in ("changes", "restore"):
        required.append("version")
    if action in ("changes", "index-text"):
        required.append("table")
    if action not in ("history", "changes"):
        required.append("confirm")
    check_fields(payload, required)
    if "confirm" in required and payload["confirm"] is not True:
        raise ValueError("請先確認操作")
    if action == "snapshot":
        return {"version": snapshot(target).name}
    if action in ("history", "changes", "restore"):
        folder = history_dir(target)
        versions = {p.name: p for p in folder.glob("*.sqlite3") if p.is_file()
                    and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]{6}\.sqlite3", p.name)}
        if action == "history":
            return {"versions": sorted(versions, reverse=True)}
        if not isinstance(payload["version"], str) or payload["version"] not in versions:
            raise ValueError("找不到指定版本")
        version = versions[payload["version"]]
        if action == "restore":
            output = target.with_name(target.stem + datetime.now().strftime("-restored-%Y%m%d-%H%M%S-%f.sqlite3"))
            with closing(sqlite3.connect(version.as_uri() + "?mode=ro", uri=True)) as old:
                backup(old, output, announce=False)
            return {"file": output.name}
        quote(payload["table"])
        with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as db:
            return version_changes(db, version, payload["table"])
    with closing(sqlite3.connect(target.as_uri() + "?mode=rw", uri=True)) as db:
        if action == "models":
            return {"installed": install_models(db)}
        explore.index_text(db, payload["table"])
        return {"indexed": payload["table"]}


def dispatch(action, payload):
    if not isinstance(payload, dict):
        raise ValueError("請傳入 JSON 物件。")
    if action in MANAGE:
        return manage(action, payload)
    if action == "advise":
        check_fields(payload, ("db", "sql"))
        if payload["db"] != "main" or "main" not in FILES:
            raise ValueError("只分析我的資料庫")
        with closing(sqlite3.connect(FILES["main"].as_uri() + "?mode=ro", uri=True)) as db:
            return explore.advise(db, payload["sql"], deadline=monotonic() + 30)
    if action in UPLOADS:
        return handle(action, payload, FILES.get("main"))
    selection = payload.get("db")
    if selection == "demo":
        target = ":memory:"
    elif isinstance(selection, str) and selection in FILES:
        target = FILES[selection].as_uri() + "?mode=ro"
    else:
        raise ValueError("可用的資料庫為 " + "、".join([*FILES, "demo"]))
    with closing(sqlite3.connect(target, uri=True, timeout=QUERY_SECONDS)) as db:
        if selection == "demo":
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
            import_batch(db, EXAMPLE / "設定.json")
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")  # 本次讀取的筆數、資料和結構使用相同快照。
        if action in ("ask", "search", "er"):
            deadline = monotonic() + QUERY_SECONDS
            db.set_progress_handler(lambda: monotonic() >= deadline, 1000)
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_RESULT)
        return READERS[action](db, payload)


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    api_only = False

    def send_body(self, status, data, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def error(self, status, message):
        self.send_body(status, encode({"error": message}))

    def send_error(self, code, message=None, explain=None):
        self.error(code, "不支援此請求。")

    def local_host(self):
        port = "" if self.server.server_port == 80 else f":{self.server.server_port}"
        hosts = self.headers.get_all("Host", [])
        return len(hosts) == 1 and hosts[0] in (f"127.0.0.1{port}", f"localhost{port}")

    def do_GET(self):
        if not self.local_host():
            return self.error(403, "只接受本機連線。")
        path = self.path.partition("?")[0]
        if self.api_only or path == "/api/info":
            if path not in ("/", "/api/info"):
                return self.error(404, "找不到此端點。")
            actions = [*READERS, *sorted(UPLOADS | MANAGE | {"advise"} if "main" in FILES else UPLOADS - {"import", "merge"})]
            available = [k for k, v in FILES.items() if v.is_file()]
            return self.send_body(200, encode({"databases": [*available, "demo"],
                                               "post": ["/api/" + action for action in actions]}))
        name = "index.html" if path == "/" else path.removeprefix("/")
        if name not in WEB:
            return self.error(404, "找不到此頁面。")
        try:
            data = (ROOT / "web" / name).read_bytes()
        except OSError:
            return self.error(500, "讀取介面檔案失敗。")
        self.send_body(200, data, MIME[name.rsplit(".", 1)[1]])

    def do_POST(self):
        action = self.path[5:] if self.path.startswith("/api/") else ""
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not re.fullmatch("[0-9]+", lengths[0]):
            return self.error(400, "請指定正確的請求長度。")
        limit = 32 if action in UPLOADS else 1
        if len(lengths[0]) > 10 or int(lengths[0]) > limit * MIB:
            return self.error(413, f"請求超過 {limit} MiB。")
        try:
            # Windows 可能在尚有未讀內容時重設連線。先讀完大小受限的本文，再回覆拒絕訊息。
            size = int(lengths[0])
            body = self.rfile.read(size)
            if len(body) != size:
                return self.error(400, "請求資料不完整。")
            if not self.local_host() or self.headers.get_all("Origin") != [f"http://{self.headers['Host']}"]:
                return self.error(403, "請使用本機網址，並讓 Origin 與伺服器的網址及埠號一致。")
            if action not in READERS and action not in UPLOADS | MANAGE | {"advise"}:
                return self.error(404, "找不到此功能。")
            if (len(self.headers.get_all("Content-Type", [])) != 1
                    or self.headers.get_content_type() != "application/json"):
                return self.error(415, "僅接受 application/json。")
            payload = json.loads(body.decode("utf-8"), parse_constant=invalid_constant)
        except TimeoutError:
            return self.error(408, "讀取請求逾時。")
        except (ValueError, RecursionError):
            return self.error(400, "請使用有效的 UTF-8 JSON。")
        try:
            data = encode(dispatch(action, payload))
        except (ValueError, OverflowError) as exc:
            return self.error(400, f"資料格式錯誤：{exc}")
        except sqlite3.Error as exc:
            code = getattr(exc, "sqlite_errorcode", None)
            if code == sqlite3.SQLITE_INTERRUPT:
                if action == "advise":
                    return self.error(408, "分析超過 30 秒，請改用命令列 advise。")
                if action == "infer":
                    return self.error(408, "鍵值分析超過 30 秒，請使用命令列 infer。")
                if action == "health":
                    return self.error(408, f"檢查超過 {HEALTH_SECONDS} 秒，可用 db.cmd check 執行完整性檢查。")
                return self.error(408, f"查詢超過 {QUERY_SECONDS} 秒，請縮小範圍。")
            if code == sqlite3.SQLITE_AUTH:
                return self.error(403, "查詢只允許讀取資料，不可寫入或載入外部資源。")
            if code == sqlite3.SQLITE_TOOBIG:
                return self.error(400, "單一值或資料列過大，請縮小查詢範圍。")
            return self.error(400, f"資料庫操作失敗：{exc}")
        except OSError:
            return self.error(500, "無法讀寫資料檔案，請確認檔案與權限。")
        except Exception as exc:
            self.log_error("處理 %s 失敗 (%s)", action, type(exc).__name__)
            return self.error(500, "處理請求時發生錯誤，請重新整理確認資料狀態。")
        self.send_body(200, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="連接埠，預設自動選取")
    parser.add_argument("--no-open", action="store_true", help="不自動開啟瀏覽器")
    parser.add_argument("--api-only", action="store_true", help="只提供 API，未指定 --db 時僅開放記憶體範例")
    parser.add_argument("--db", type=Path, help="指定已初始化的 Linkbase SQLite 檔案")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("連接埠須介於 0 至 65535。")
    Handler.api_only = args.api_only or not (ROOT / "web" / "index.html").is_file()
    if Handler.api_only:
        FILES.clear()
    if args.db:
        path = args.db.resolve()
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("SELECT * FROM 匯入清單 LIMIT 0")
        except sqlite3.Error as exc:
            parser.error(f"請指定已初始化的 Linkbase 資料庫：{exc}")
        FILES["main"] = path
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if not Handler.api_only and not args.no_open:
            webbrowser.open(url)
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        sys.exit(f"本機伺服器啟動失敗：{exc}")
