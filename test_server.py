import base64
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from zipfile import ZipFile

import database
import server


class ServerTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target = root / "資料庫.sqlite3"
        self.enterContext(patch.dict(server.FILES, main=target))
        with closing(sqlite3.connect(target)) as db:
            db.executescript(database.SCHEMA.read_text(encoding="utf-8"))

        httpd = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), server.Handler))
        self.host = f"127.0.0.1:{httpd.server_port}"
        Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(httpd.shutdown)

    def post(self, action, status=200, origin=None, **payload):
        headers = {"Origin": origin or f"http://{self.host}", "Content-Type": "application/json"}
        with closing(HTTPConnection(self.host, timeout=8)) as client:
            client.request("POST", "/api/" + action, json.dumps(payload).encode(), headers)
            response = client.getresponse()
            result = json.loads(response.read())
            self.assertEqual(response.status, status, result)
            if status != 200:
                self.assertTrue(result["error"])
            return result

    def test_infer_merge_ask_er_and_live_search(self):
        def upload(name, text):
            return {"name": name, "data": base64.b64encode(text.encode()).decode()}

        files = [upload("顧客.csv", "顧客編號,姓名\n001,小禾\n002,小安\n"),
                 upload("訂單.csv", "訂單編號,顧客編號\nA,001\nB,001\n")]
        plan = self.post("infer", files=files)
        self.post("import", files=files, **plan, confirm=True)
        self.assertIn("||--o{", self.post("er", db="main")["mermaid"])
        with closing(sqlite3.connect(server.FILES["main"])) as db:
            server.explore.index_text(db, "顧客")
        delta = dict(table="顧客", files=[upload("change.csv", "顧客編號,姓名\n001,陳小禾\n003,張小芳\n")])
        self.post("merge", 400, **delta, confirm=False)
        self.assertEqual(self.post("merge", **delta, confirm=True)["changed"], 2)
        self.assertEqual(self.post("search", db="main", table="顧客", term="陳小禾")["rows"], [["001", "陳小禾"]])
        self.assertEqual(self.post("ask", db="main", question="顧客有幾筆？")["rows"], [[3]])
        self.assertEqual(self.post("ask", db="demo", question="加總 訂單明細的數量")["rows"], [[9]])
        self.assertEqual(self.post("ask", db="main", question="列出 顧客 姓名包含小禾")["rows"], [["001", "陳小禾"]])
        self.assertEqual(self.post("ask", db="main", question="列出 顧客 姓名等於' OR 1=1 --")["rows"], [])
        self.post("ask", 400, db="main", question="刪除 顧客")

    def test_desktop_actions_enforce_target_confirmation_and_history_scope(self):
        self.post("models", 400, db="main", confirm=False)
        self.post("snapshot", 400, db="demo", confirm=True)
        self.post("index-text", 400, db="main", confirm=False, table="park")
        self.post("restore", 400, db="main", confirm=True, version="../資料庫.sqlite3")
        self.post("advise", 400, db="main", sql="DELETE FROM park")
        self.assertEqual(self.post("history", db="main")["versions"], [])
        self.assertEqual(len(self.post("models", db="main", confirm=True)["installed"]), 25)
        version = self.post("snapshot", db="main", confirm=True)["version"]
        self.assertEqual(self.post("history", db="main")["versions"], [version])
        self.post("restore", 400, db="main", confirm=True, version=version, destination="bad.sqlite3")
        restored = self.post("restore", db="main", confirm=True, version=version)
        self.assertTrue(server.FILES["main"].with_name(restored["file"]).is_file())

    def test_related_rows_with_search_and_pagination(self):
        detail = {"db": "demo", "table": "訂單明細"}
        page = self.post("table", **detail, match={"商品編號": "P002"}, search="o00",
                         sort="訂單編號", desc=True, page=2, size=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["rows"], [["O001", "P002", 3, 20]])
        pair = {"訂單編號": "O001", "商品編號": "P001"}
        self.assertEqual(self.post("table", **detail, match=pair, search="o00")["rows"],
                         [["O001", "P001", 2, 80]])
        self.assertEqual(self.post("table", **detail, match=pair, search="20")["total"], 0)
        self.assertEqual(self.post("table", **detail, match={"商品編號": "' OR 1=1 --"})["total"], 0)
        self.post("table", 400, **detail, match={"未知欄位": "001"})

    def test_projected_range_pages(self):
        request = dict(db="demo", table="訂單明細", fields=["成交單價", "訂單編號"],
                       filters=[dict(field="數量", op="gte", value=1),
                                dict(field="數量", op="lt", value=3)],
                       sort="數量", desc=True, search="o00", match={"商品編號": "P001"}, size=1)
        self.assertEqual(self.post("table", **request),
                         dict(columns=request["fields"], rows=[[80, "O001"]], total=2))
        request["include_total"] = False
        for page, rows, more in [(1, [[80, "O001"]], True), (2, [[75, "O002"]], False), (3, [], False)]:
            self.assertEqual(self.post("table", **request, page=page),
                             dict(columns=request["fields"], rows=rows, has_more=more))
        for invalid in ([], ["商品編號"] * 2, ["不存在"], "商品編號", [None]):
            self.post("table", 400, db="demo", table="商品", fields=invalid)
        for invalid in [dict(field="數量", op="> 0 OR", value=1), dict(field="數量", op="gt", value=True),
                        dict(field="不存在", op="lte", value=2)]:
            self.post("table", 400, db="demo", table="訂單明細", filters=[invalid])
        self.post("table", 400, db="demo", table="商品", include_total=0)

    def test_sql_read_only(self):
        result = self.post("query", db="demo", sql="""
            WITH 交易 AS (SELECT 訂單編號, 數量 * 成交單價 AS 小計 FROM 訂單明細)
            SELECT SUM(小計) AS 合計 FROM 交易 WHERE 訂單編號 = 'O001'
        """)
        self.assertEqual(result, {"columns": ["合計"], "rows": [[220]], "truncated": False})
        self.post("query", 400, db="demo", sql="DELETE FROM 顧客")
        self.post("query", 403, db="demo", sql="WITH x AS (SELECT 1) DELETE FROM 顧客")
        self.post("query", 400, db="demo", sql="SELECT 1; SELECT 2")
        self.post("query", 400, db="demo", sql="ATTACH ':memory:' AS extra")

    def test_coverage_counts_composite_parents_once_and_surfaces_broken_links(self):
        sources = {"班級.csv": "年度,班名\n2025,A\n2025,B\n2026,A\n",
                   "學生.csv": "學號,入學年,班級\n001,2025,A\n002,2025,A\n003,2026,A\n"}
        files = [{"name": name, "data": base64.b64encode(text.encode()).decode()}
                 for name, text in sources.items()]
        tables = [
            {"name": "班級", "file": "班級.csv", "primary_key": ["年度", "班名"]},
            {"name": "學生", "file": "學生.csv", "primary_key": ["學號"], "foreign_keys": [
                {"columns": ["入學年", "班級"], "table": "班級", "references": ["年度", "班名"]}]},
        ]
        self.post("import", files=files, tables=tables, confirm=True)
        report = self.post("health", db="main")
        self.assertIsNone(report["issue"])
        link, = report["coverage"]
        self.assertEqual((link["total"], link["unused"]), (3, 1))
        unmatched = self.post("query", db="main", sql=link["sql"])
        self.assertEqual(unmatched["rows"], [["2025", "B"]])
        with closing(sqlite3.connect(server.FILES["main"])) as db:
            db.execute("PRAGMA foreign_keys = OFF")
            db.execute("DELETE FROM 班級 WHERE 年度 = '2025' AND 班名 = 'A'")
            db.commit()
        broken = self.post("health", db="main")
        self.assertIn("學生", broken["issue"])
        self.assertIn("班級", broken["issue"])
        self.assertEqual(broken["coverage"], [])

    def test_validate_without_db_collects_errors_and_keeps_checking(self):
        rows = "班級,編號,分數\nA,001,40\nA,001,12\nB,001,9\nA,002,錯\nA,003\n" + "A,,40\n" * 100
        files = [{"name": "學生.csv", "data": base64.b64encode(rows.encode()).decode()}]
        tables = [{"name": "學生", "file": "學生.csv", "primary_key": ["班級", "編號"], "types": {"分數": "INTEGER"}}]
        with patch.dict(server.FILES, clear=True):
            self.post("import", 400, files=files, tables=tables, confirm=True)
            self.post("validate", 400, files=files, tables=tables, confirm=True)
            self.assertEqual(len(self.post("preview", files=files)["sheets"][0]["rows"]), 3)
            result = self.post("validate", files=files, tables=tables)
        self.assertFalse(result["ok"])
        self.assertEqual(result["tables"][0]["rows"], 105)
        self.assertEqual(result["error_count"], 103)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["errors"]), 100)
        self.assertEqual([e["record"] for e in result["errors"][:4]], [2, 4, 5, 6])
        self.assertIn("UNIQUE", result["errors"][0]["message"])
        self.assertEqual(result["errors"][1]["column"], "分數")
        self.assertEqual(result["errors"][3]["column"], "編號")

    def test_csv_preview_confirmation_and_links(self):
        sources = {"學生.csv": "學號,班級代碼\n001,A\n", "班級.tsv": "code\t班名\nA\t甲班\n"}
        files = [{"name": name, "data": base64.b64encode(text.encode()).decode()}
                 for name, text in sources.items()]
        preview = self.post("preview", files=files)
        self.assertEqual(preview["sheets"][0]["rows"], [["001", "A"]])
        self.assertEqual(preview["sheets"][1]["columns"], ["code", "班名"])
        # 網頁可以先選子表，再選父表。
        tables = [
            {"name": "學生", "file": "學生.csv", "primary_key": ["學號"], "foreign_keys": [
                {"columns": ["班級代碼"], "table": "班級", "references": ["代碼"]}]},
            {"name": "班級", "file": "班級.tsv", "primary_key": ["代碼"], "rename": {"code": "代碼"}},
        ]
        self.post("import", 403, origin="https://example.org", files=files, tables=tables, confirm=True)
        self.post("import", 400, files=files, tables=tables, confirm=False)
        trial = self.post("validate", files=files, tables=tables)
        self.assertTrue(trial["ok"])
        self.assertEqual(trial["groups"], [["學生", "班級"]])
        self.assertEqual(self.post("table", db="main", table="匯入批次")["total"], 0)
        self.assertEqual(self.post("import", files=files, tables=tables, confirm=True), {"batch": 1})
        self.assertEqual(self.post("table", db="main", table="匯入批次")["total"], 1)
        schema = self.post("schema", db="main")
        catalog = self.post("schema", db="main", counts=False)
        self.assertTrue(all(t["count"] is None for t in catalog["tables"]))
        student = next(t for t in catalog["tables"] if t["name"] == "學生")
        self.assertTrue(student["columns"][0]["required"])
        self.assertEqual(student["source"]["file"], "學生.csv")
        self.assertEqual(student["source"]["batch"], 1)
        self.assertEqual(student["source"]["rows"], 1)
        self.assertEqual(schema["groups"], [["學生", "班級"]])
        self.assertIn({"child": "學生", "parent": "班級", "columns": ["班級代碼"],
                       "references": ["代碼"]}, schema["links"])
        self.assertEqual(self.post("table", db="main", table="學生")["rows"], [["001", "A"]])

    @unittest.skipUnless(find_spec("openpyxl"), "Excel 測試需要 openpyxl")
    def test_xlsx_duplicate_after_preview_preserves_row_error(self):
        from openpyxl import Workbook

        data = BytesIO()
        with closing(Workbook()) as book:
            book.active.title = "名單"
            for value in ("學號", "001", "002", "003", "001", "=1+2", "002"):
                book.active.append([value])
            book.save(data)
        files = [{"name": "學生.xlsx", "data": base64.b64encode(data.getvalue()).decode()}]
        tables = [{"name": "學生", "file": "學生.xlsx", "sheet": "名單", "primary_key": ["學號"]}]
        self.assertEqual(len(self.post("preview", files=files)["sheets"][0]["rows"]), 3)
        errors = self.post("validate", files=files, tables=tables)["errors"]
        self.assertEqual([e["record"] for e in errors], [4, 5, 6])
        self.assertEqual(errors[1]["column"], "學號")
        self.assertIn("名單!A6", errors[1]["message"])
        result = self.post("import", 400, files=files, tables=tables, confirm=True)
        self.assertIn("第 4 筆", result["error"])
        self.assertRegex(result["error"], "UNIQUE|重複")
        self.assertEqual(self.post("table", db="main", table="匯入批次")["total"], 0)

    @unittest.skipUnless(find_spec("openpyxl"), "Excel 測試需要 openpyxl")
    def test_xlsx_corrupt_manifest_returns_format_error(self):
        data = BytesIO()
        with ZipFile(data, "w") as book:
            book.writestr("[Content_Types].xml", b"<Types>")
        files = [{"name": "損毀.xlsx", "data": base64.b64encode(data.getvalue()).decode()}]
        result = self.post("preview", 400, files=files)
        self.assertRegex(result["error"], "Excel|XLSX|xlsx")


if __name__ == "__main__":
    unittest.main()
