import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path


class ImportTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = root / "測試.sqlite3"
        self.config = root / "設定.json"
        self.orders = root / "訂單.csv"
        (root / "顧客.csv").write_text("編號,姓名\n001,王明\n1,李華\n", encoding="utf-8")
        tables = [
            {"name": "顧客", "file": "顧客.csv", "primary_key": ["編號"]},
            {"name": "訂單", "file": "訂單.csv", "primary_key": ["訂單號"],
             "types": {"金額": "INTEGER"},
             "foreign_keys": [
                 {"columns": ["顧客編號"], "table": "顧客", "references": ["編號"]}
             ]},
        ]
        self.config.write_text(json.dumps({"tables": tables}, ensure_ascii=False), encoding="utf-8")
        self.cli("init")

    def cli(self, *args, success=True, source=None):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", Path(__file__).with_name("database.py"),
             "--db", source or self.db, *args],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout if success or "--json" in args else result.stderr

    def test_catalog_separates_import_history_from_live_counts(self):
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,50\n", encoding="utf-8")
        self.cli("import", self.config)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM 訂單")
        for args, expected in [((), None), (("--counts",), 0)]:
            result = json.loads(self.cli("catalog", *args))
            orders = next(t for t in result["tables"] if t["name"] == "訂單")
            self.assertEqual(orders["source"]["rows"], 1)
            self.assertEqual(orders["count"], expected)
            self.assertEqual(orders["columns"][0]["pk"], 1)
            self.assertIn({"child": "訂單", "columns": ["顧客編號"],
                           "parent": "顧客", "references": ["編號"]}, result["links"])

    def test_inspect_counts_whole_file_without_a_database(self):
        missing = self.db.with_name("未建立.sqlite3")
        self.orders.write_text('代碼;備註\n001;"甲;乙"\n002;\n003;"兩\n行"\n004;\n', encoding="utf-8-sig", newline="")
        result = json.loads(self.cli("inspect", self.orders, source=missing))
        self.assertFalse(missing.exists())
        self.assertEqual(result, {
            "file": self.orders.name, "sheet": None, "delimiter": ";", "delimiter_method": "sniffer",
            "columns": ["代碼", "備註"], "row_count": 4, "null_counts": {"代碼": 0, "備註": 2},
            "sample": [["001", "甲;乙"], ["002", None], ["003", "兩\n行"]],
        })

    def test_inspect_delimiters_and_fallback(self):
        for ext, sep, method in ((".csv", "|", "sniffer"), (".csv", "\t", "sniffer"),
                                 (".tsv", "\t", "tsv"), (".csv", "~", "manual")):
            with self.subTest(ext=ext, sep=sep):
                path = self.orders.with_suffix(ext)
                path.write_text(f"id{sep}name\n001{sep}小明\n", encoding="utf-8")
                args = ["--delimiter", sep] if method == "manual" else []
                result = json.loads(self.cli("inspect", path, *args))
                self.assertEqual((result["delimiter"], result["delimiter_method"]), (sep, method))
                self.assertEqual(result["sample"], [["001", "小明"]])
        self.orders.write_text("id\n", encoding="utf-8")
        result = json.loads(self.cli("inspect", self.orders))
        self.assertEqual((result["delimiter"], result["delimiter_method"]), (",", "fallback"))
        self.assertEqual((result["row_count"], result["sample"]), (0, []))

    def test_inspect_rejects_bad_headers_and_malformed_rows_beyond_preview(self):
        self.orders.write_text("id,id\n1,2\n", encoding="utf-8")
        self.assertIn("欄位重複", self.cli("inspect", self.orders, success=False))
        self.orders.write_text("id;name\n1;a\n2;b\n3;c\n4\n", encoding="utf-8")
        self.assertIn("第 4 筆資料預期 2 欄，讀到 1 欄", self.cli("inspect", self.orders, success=False))

    def test_backup_restores_committed_relations_and_refuses_overwrite(self):
        snapshot = self.db.with_name("匯入後快照.sqlite3")
        restored = self.db.with_name("復原副本.sqlite3")
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,30\n", encoding="utf-8")
        self.cli("import", self.config)
        with closing(sqlite3.connect(self.db)) as db:
            # 在連線尚未關閉時備份，快照也必須包含已提交至 WAL 的變更。
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("UPDATE 訂單 SET 金額 = 50")
            db.commit()
            self.cli("backup", snapshot)
            db.execute("UPDATE 訂單 SET 金額 = 70")
            db.commit()
            self.cli("backup", snapshot, success=False)
            self.assertEqual(db.execute("SELECT 金額 FROM 訂單").fetchone(), (70,))

        self.cli("backup", restored, source=snapshot)
        self.assertIn("匯入表共 2 張，依外鍵分為 1 組", self.cli("check", source=restored))
        with closing(sqlite3.connect(restored)) as db:
            rows = db.execute("SELECT 姓名, 金額 FROM 顧客 JOIN 訂單 ON 編號 = 顧客編號")
            self.assertEqual(rows.fetchall(), [("王明", 50)])

    def test_backup_rejects_orphans_without_leaving_output(self):
        snapshot = self.db.with_name("快照.sqlite3")
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,30\n", encoding="utf-8")
        self.cli("import", self.config)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA foreign_keys = OFF")
            db.execute("DELETE FROM 顧客 WHERE 編號 = '001'")
            db.commit()
            self.assertIsNotNone(db.execute("PRAGMA foreign_key_check").fetchone())
        self.assertIn("外鍵", self.cli("backup", snapshot, success=False))
        self.assertFalse(snapshot.exists())

    def test_join_and_reimport_preserve_original(self):
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,30\nB,001,20\nC,1,70\n", encoding="utf-8")
        self.cli("import", self.config)
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,999\n", encoding="utf-8")
        self.cli("import", self.config, success=False)
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute("""
                SELECT 編號, 姓名, COUNT(*), SUM(金額)
                FROM 顧客 JOIN 訂單 ON 編號 = 顧客編號
                GROUP BY 編號, 姓名 ORDER BY 編號
            """).fetchall()
            self.assertEqual(rows, [("001", "王明", 2, 50), ("1", "李華", 1, 70)])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM 匯入批次").fetchone(), (1,))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            keys = db.execute("PRAGMA foreign_key_list(訂單)").fetchall()
            self.assertIn(("顧客", "顧客編號", "編號"), [key[2:5] for key in keys])

    @unittest.skipUnless(find_spec("openpyxl"), "Excel 測試需要 openpyxl")
    def test_two_sheets_share_source_and_keep_empty_last_cell(self):
        from openpyxl import Workbook

        path = self.config.with_name("資料.xlsx")
        config = json.loads(self.config.read_text(encoding="utf-8"))
        with closing(Workbook()) as book:
            customers = book.active
            customers.title = "名單"
            customers.append(["編號", "姓名"])
            customers.append(["001", "王明"])
            orders = book.create_sheet("明細")
            orders.append(["訂單號", "顧客編號", "金額"])
            orders.append(["A", "001", 30])
            orders.append(["B", "001"])
            for table, sheet in zip(config["tables"], book.sheetnames):
                table.update(file=path.name, sheet=sheet)
            book.save(path)
        report = json.loads(self.cli("inspect", path, "--sheet", "明細"))
        self.assertIsNone(report["delimiter"])
        self.assertEqual(report["sample"], [["A", "001", "30"], ["B", "001", None]])
        self.assertEqual(report["null_counts"]["金額"], 1)
        self.config.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        self.cli("import", self.config)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM 來源檔案").fetchone(), (1,))
            self.assertCountEqual(db.execute("SELECT 資料表名, 工作表, 匯入筆數 FROM 匯入清單"),
                                  [("顧客", "名單", 1), ("訂單", "明細", 2)])
            rows = db.execute("SELECT 姓名, 訂單號, 金額 FROM 顧客 JOIN 訂單 ON 編號 = 顧客編號")
            self.assertCountEqual(rows, [("王明", "A", 30), ("王明", "B", None)])

    def test_orphan_rolls_back_tables_and_import_history(self):
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,30\nB,999,20\n", encoding="utf-8")
        report = json.loads(self.cli("validate", self.config, "--json", success=False))
        self.assertFalse(report["ok"])
        self.assertEqual(report["error_count"], 1)
        self.assertEqual(report["errors"][0]["record"], 2)
        self.assertIn("FOREIGN KEY", report["errors"][0]["message"])
        self.cli("import", self.config, success=False)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute(
                "SELECT name FROM sqlite_schema WHERE name IN ('顧客', '訂單')"
            ).fetchall(), [])
            counts = db.execute("""
                SELECT (SELECT COUNT(*) FROM 匯入批次),
                       (SELECT COUNT(*) FROM 來源檔案),
                       (SELECT COUNT(*) FROM 資料表來源)
            """).fetchone()
            self.assertEqual(counts, (0, 0, 0))

    def test_switch_sources_and_validate_without_writing(self):
        # 同一組主外鍵，改用英文表頭、不同分隔符和欄位順序。
        customer, order = json.loads(self.config.read_text(encoding="utf-8"))["tables"]
        customer.update(file="names.tsv", rename={"name": "姓名", "id": "編號"})
        order.update(delimiter=";", rename={"buyer": "顧客編號", "amount": "金額", "num": "訂單號"})
        self.config.with_name("names.tsv").write_text("name\tid\n林田\t001\n", encoding="utf-8")
        self.orders.write_text("buyer;amount;num\n001;35;A\n", encoding="utf-8")
        self.config.write_text(json.dumps({"tables": [customer, order]}), encoding="utf-8")
        before = self.db.read_bytes()
        self.assertIn("依外鍵分為 1 組", self.cli("validate", self.config))
        self.assertEqual(self.db.read_bytes(), before)
        self.cli("import", self.config)
        result = self.cli("query", "SELECT 編號, 姓名, 金額 FROM 顧客 JOIN 訂單 ON 編號 = 顧客編號")
        self.assertIn("001 | 林田 | 35", result)
        self.orders.write_text("buyer;amount;num\n999;42;X\n", encoding="utf-8")
        self.assertIn("FOREIGN KEY", self.cli("validate", self.config, success=False))
        self.assertIn("A | 35", self.cli("query", "SELECT 訂單號, 金額 FROM 訂單"))

    def test_invalid_mapping_cannot_overwrite_columns(self):
        table = {"name": "人員", "file": "顧客.csv", "primary_key": ["編號"]}
        for change in ({"rename": {"拼錯": "id"}}, {"rename": {"姓名": "編號"}}, {"delimiter": "||"}):
            with self.subTest(change=change):
                self.config.write_text(json.dumps({"tables": [table | change]}), encoding="utf-8")
                self.cli("import", self.config, success=False)
        self.assertIn("尚無匯入表", self.cli("check"))

    def test_disconnected_tables_do_not_pass_as_related_by_sharing_a_batch(self):
        self.assertIn("尚無匯入表", self.cli("check"))
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,30\n", encoding="utf-8")
        config = json.loads(self.config.read_text(encoding="utf-8"))
        del config["tables"][1]["foreign_keys"]
        self.config.write_text(json.dumps(config), encoding="utf-8")
        self.assertIn("不同組之間沒有外鍵路徑", self.cli("import", self.config))
        self.assertIn("分為 2 組", self.cli("check"))

    def test_conflicting_table_cannot_break_metadata_queries(self):
        plan = json.loads(self.config.read_text(encoding="utf-8"))
        self.orders.write_text("訂單號,顧客編號,金額\nA,001,30\n", encoding="utf-8")
        plan["tables"][1]["name"] = "Pragma_Foreign_Key_List"
        self.config.write_text(json.dumps(plan), encoding="utf-8")
        self.cli("import", self.config, success=False)
        self.assertIn("尚無匯入表", self.cli("check"))

    def test_many_to_many_through_detail_table(self):
        example = Path(__file__).with_name("範例")
        self.cli("import", example / "設定.json")
        self.assertIn("匯入表共 4 張，依外鍵分為 1 組", self.cli("check"))
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute((example / "查詢.sql").read_text(encoding="utf-8")).fetchall()
            self.assertEqual(rows, [("001", "小禾", 2, 6, 295), ("002", "小澄", 1, 3, 160),
                                    ("003", "小晴", 0, 0, 0)])
            db.execute("PRAGMA foreign_keys = ON")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO 訂單明細 VALUES ('O001', 'P001', 1, 80)")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO 訂單明細 VALUES ('O001', 'P999', 1, 80)")


if __name__ == "__main__":
    unittest.main()
