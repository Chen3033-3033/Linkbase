"""Local schema discovery, search and query tools for Linkbase."""
import re
import sqlite3
from contextlib import closing
from itertools import chain, combinations
from math import isfinite
from time import monotonic

from database import data_columns, foreign_links, names, open_excel, primary_columns, quote, source


def input_sheets(paths):
    for path in paths:
        if path.suffix.lower() == ".xlsx":
            with open_excel(path) as book:
                sheets = [sheet.title for sheet in book.worksheets]
            for title in sheets:
                yield path, title
        else:
            yield path, None


def infer(paths, *, deadline=None):
    """Suggest a reviewable import plan using complete columns, never a row sample."""
    from ingest import ordered_tables

    plans = []
    candidates = {}
    with closing(sqlite3.connect("")) as work:
        if deadline is not None:
            work.set_progress_handler(lambda: monotonic() >= deadline, 1000)
        for index, (path, sheet) in enumerate(input_sheets(paths)):
            name = sheet or path.stem
            table = f"t{index}"
            with source(path, sheet) as rows:
                columns = next(rows, None)
                names(columns)
                work.execute(f"CREATE TABLE {table} ({', '.join(quote(c)+' TEXT' for c in columns)})")
                insert = f"INSERT INTO {table} VALUES ({','.join('?' for _ in columns)})"
                for n, row in enumerate(rows, 1):
                    if len(row) != len(columns):
                        raise ValueError(f"{path.name} 第 {n} 筆欄數不符")
                    work.execute(insert, [None if v is None or not str(v).strip() else str(v) for v in row])
            if not work.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                raise ValueError(f"{path.name} 沒有資料可判斷鍵值")
            ids = [c for c in columns if re.search(r"(編號|代碼|序號|_id|^id|[a-z]Id|ID|_code)$", c)]
            ids.sort(key=lambda c: (not c.casefold().startswith(name.casefold()), c.casefold() != "id"))
            usable = [c for c in ids if not work.execute(
                f"SELECT 1 FROM {table} WHERE {quote(c)} IS NULL LIMIT 1").fetchone()]
            choices = [(c,) for c in usable]
            if not choices:
                choices = [(c,) for c in columns if not work.execute(
                    f"SELECT 1 FROM {table} WHERE {quote(c)} IS NULL LIMIT 1").fetchone()]
            for key in chain(choices, combinations(usable, 2)):
                unique = not work.execute(
                    f"SELECT 1 FROM {table} GROUP BY {names(list(key))} HAVING count(*)>1 LIMIT 1").fetchone()
                if unique:
                    break
            else:
                raise ValueError(f"{path.name} 無法推斷可靠主鍵，請手動指定")
            work.execute(f"CREATE UNIQUE INDEX pk{index} ON {table} ({names(list(key))})")
            spec = dict(name=name, file=path.name, primary_key=list(key))
            if sheet:
                spec["sheet"] = sheet
            plans.append(spec)
            candidates[table] = (columns, key)

        for i, spec in enumerate(plans):
            child = f"t{i}"
            columns, primary = candidates[child]
            matches = {}
            for j, parent in enumerate(plans):
                ref = parent["primary_key"]
                if i == j:
                    continue
                local = ref
                if len(ref) == 1 and ref[0].lower() in ("id", "code", "編號", "代碼"):
                    stem = parent["name"].casefold().removesuffix("s")
                    local = [c for c in columns if c.casefold().replace("_", "") == stem + ref[0].lower()]
                if tuple(local) == primary or len(local) != len(ref) or not set(local) <= set(columns):
                    continue
                condition = " AND ".join(f"p.{quote(r)}=c.{quote(c)}" for c, r in zip(local, ref))
                if not work.execute(f"SELECT 1 FROM {child} c WHERE NOT EXISTS "
                                    f"(SELECT 1 FROM t{j} p WHERE {condition}) LIMIT 1").fetchone():
                    matches.setdefault(tuple(local), []).append(
                        dict(table=parent["name"], columns=local, references=ref))
            for options in matches.values():
                if len(options) == 1:
                    spec.setdefault("foreign_keys", []).append(options[0])
    return {"tables": ordered_tables(plans, {p.name: p for p in paths}, {})}


def diagram(db):
    """Mermaid ER with safe aliases for arbitrary spreadsheet names."""
    def label(value):
        return "".join(c if c.isalnum() or c == "_" else f"#{ord(c)};" for c in value)

    tables = {name: f"T{i}" for i, (name,) in enumerate(
        db.execute("SELECT 資料表名 FROM 資料表來源 ORDER BY 資料表名"))}
    links = [link for link in foreign_links(db) if link["child"] in tables and link["parent"] in tables]
    keys = {(link["child"], c) for link in links for c in link["columns"]}
    lines = ["erDiagram"]
    for name, alias in tables.items():
        lines.append(f'    {alias}["{label(name)}"] {{')
        for i, (col, kind, pk) in enumerate(data_columns(db, name)):
            tags = ", ".join(k for k, used in [("PK", pk), ("FK", (name, col) in keys)] if used)
            lines.append(f'        {kind} col{i} {tags} "{label(col)}"')
        lines.append("    }")
    for link in links:
        text = label(", ".join(link["columns"]))
        lines.append(f'    {tables[link["parent"]]} ||--o{{ {tables[link["child"]]} : "{text}"')
    return "\n".join(lines)


def question_sql(db, question):
    """Parse a constrained Chinese query into one bound SELECT."""
    if not isinstance(question, str) or len(question) > 1024:
        raise ValueError("請輸入 1024 字以內的中文問題")
    question = question.strip().rstrip("？?")
    if question.endswith("有幾筆"):
        question = "統計 " + question.removesuffix("有幾筆").strip()
    match = re.fullmatch(r"(列出|查詢|統計|加總)\s*([^\s？?]+?)(?:的(\S+?))?"
                         r"(?:\s+(\S+?)(等於|大於|小於|包含)(.+?))?", question)
    if not match:
        raise ValueError("例如：統計 訂單 或 列出 顧客 顧客姓名包含王")
    verb, table, measure, col, op, value = match.groups()
    fields = {c: typ for c, typ, _ in data_columns(db, table)}
    if (measure and measure not in fields) or (col and col not in fields):
        raise ValueError("請檢查欄位名稱")
    params = []
    if verb == "加總":
        if fields.get(measure) not in ("INTEGER", "REAL"):
            raise ValueError("請指定數值欄位，例如 加總 訂單明細的數量")
        expression = f"SUM({quote(measure)})"
    elif verb == "統計":
        if measure:
            raise ValueError("統計請指定表名")
        expression = "COUNT(*)"
    else:
        expression = quote(measure) if measure else "*"
    sql = f"SELECT {expression} FROM {quote(table)}"
    if col:
        if op == "包含":
            sql += f" WHERE instr({quote(col)}, ?) > 0"
        else:
            if fields[col] == "INTEGER":
                value = int(value)
            elif fields[col] == "REAL":
                value = float(value)
                if not isfinite(value):
                    raise ValueError("請輸入有限數值")
            operator = {"等於": "=", "大於": ">", "小於": "<"}[op]
            sql += f" WHERE {quote(col)} {operator} ?"
        params.append(value)
    return sql + " LIMIT 100", params


def advise(db, sql, *, deadline=None):
    """Try individual column indexes on a disposable copy of a real SELECT."""
    if db.in_transaction:
        raise ValueError("索引分析前請結束寫入交易")
    if not isinstance(sql, str) or not re.match(r"(?is)^\s*SELECT\b", sql):
        raise ValueError("索引分析只接受單一 SELECT")
    with closing(sqlite3.connect("")) as trial:
        def progress(status, remaining, total):
            if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise ValueError("資料庫忙碌，請稍後再試")
            if deadline is not None and monotonic() >= deadline:
                raise ValueError("分析逾時，請改用命令列 advise")

        db.backup(trial, pages=512, progress=progress)
        if deadline is not None:
            trial.set_progress_handler(lambda: monotonic() >= deadline, 1000)
        registered = {name for name, in trial.execute("SELECT 資料表名 FROM 資料表來源")}
        reads = set()

        def track(action, table, column, schema, origin):
            if action == sqlite3.SQLITE_READ and table in registered and column:
                reads.add((table, column))
            return sqlite3.SQLITE_OK

        def plan():
            return [r[3] for r in trial.execute("EXPLAIN QUERY PLAN " + sql)]

        trial.set_authorizer(track)
        original = plan()
        trial.set_authorizer(None)
        suggestions = []
        for table, column in sorted(reads):
            index = f"lb_idx_{table}_{column}"
            if trial.execute("SELECT 1 FROM sqlite_schema WHERE name=? COLLATE NOCASE", (index,)).fetchone():
                continue
            ddl = f"CREATE INDEX {quote(index)} ON {quote(table)} ({quote(column)})"
            trial.execute("SAVEPOINT candidate")
            trial.execute(ddl)
            after = plan()
            more_searches = sum("SEARCH " in r for r in after) > sum("SEARCH " in r for r in original)
            less_sorting = sum("TEMP B-TREE" in r for r in after) < sum("TEMP B-TREE" in r for r in original)
            if any(index in row for row in after) and (more_searches or less_sorting):
                suggestions.append(dict(sql=ddl, plan=after))
            trial.execute("ROLLBACK TO candidate")
            trial.execute("RELEASE candidate")
        return dict(plan=original, suggestions=suggestions)


def search_schema(db, table):
    columns = data_columns(db, table)
    texts = [col for col, typ, _ in columns if typ == "TEXT"]
    if not texts:
        raise ValueError("沒有文字欄位可搜尋")
    pk = primary_columns(columns)
    return "lb_fts_" + table.encode().hex(), texts, pk


def index_text(db, table):
    if db.in_transaction:
        raise ValueError("建立索引前請結束目前交易")
    index, texts, pk = search_schema(db, table)
    fields = ", ".join(f"c{i}" for i in range(len(texts)))

    def key(prefix):
        return "json_array(" + ", ".join(prefix + quote(c) for c in pk) + ")"

    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute(f"CREATE VIRTUAL TABLE {index} USING fts5(doc_key UNINDEXED, {fields}, tokenize='trigram')")
        db.execute(f"INSERT INTO {index} SELECT {key('')}, {names(texts)} FROM {quote(table)}")
        remove = f"DELETE FROM {index} WHERE doc_key={key('old.')};"
        values = ", ".join("new." + quote(c) for c in texts)
        add = f"INSERT INTO {index} VALUES ({key('new.')}, {values});"
        for event, body in [("insert", add), ("delete", remove), ("update", remove + add)]:
            db.execute(f"CREATE TRIGGER {index}_{event} AFTER {event} ON {quote(table)} BEGIN {body} END")
        db.execute("COMMIT")
    except BaseException:
        db.rollback()
        raise


def search(db, table, term):
    index, texts, pk = search_schema(db, table)
    if not isinstance(term, str) or not term.strip() or "\0" in term:
        raise ValueError("搜尋詞不可空白或含空字元")
    if len(term) < 3:
        condition = " OR ".join(f"instr(lower({quote(c)}), lower(?1))>0" for c in texts)
        return db.execute(f"SELECT * FROM {quote(table)} WHERE {condition} LIMIT 100", (term,))
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (index,)).fetchone():
        raise ValueError("請先用 index-text 建立全文索引")
    join = " AND ".join(f't.{quote(c)}=json_extract(f.doc_key, \'$[{i}]\')' for i, c in enumerate(pk))
    phrase = '"' + term.replace('"', '""') + '"'
    return db.execute(f"SELECT t.* FROM {index}(?) f JOIN {quote(table)} t ON {join} ORDER BY f.rank LIMIT 100",
                      (phrase,))
