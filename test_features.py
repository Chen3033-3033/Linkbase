import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path

import database
import explore
import server


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "正式.sqlite3"
        self.db = self.enterContext(closing(sqlite3.connect(self.path)))
        self.db.executescript(database.SCHEMA.read_text(encoding="utf-8"))

    def cli(self, *args):
        return subprocess.run([sys.executable, "-X", "utf8", database.ROOT / "database.py",
                               "--db", self.path, *args], check=True, capture_output=True,
                              encoding="utf-8", timeout=20).stdout

    def delta(self, name, csv):
        file = self.root / "更新.csv"
        file.write_text(csv, encoding="utf-8")
        return database.merge(self.db, name, file)

    def test_models_registered_and_usable_by_existing_backend(self):
        database.import_batch(self.db, database.EXAMPLE / "設定.json")
        installed = json.loads(self.cli("models"))
        self.assertEqual(len(installed), 25)
        catalog = database.catalog(self.db)
        data = {t["name"] for t in catalog["tables"] if t["kind"] == "data"}
        self.assertEqual(len(data), 29)
        self.assertTrue(set(installed) <= data)
        self.assertIn(["aqs_county", "aqs_sample", "aqs_site"], catalog["groups"])
        self.delta("aqs_county", "state,county\n01,001\n")
        self.delta("aqs_site", "state,county,site\n01,001,0001\n")
        self.delta("aqs_sample", "sample_id,state,county,site,parameter,measured_at,value\n"
                   "A,01,001,0001,p,2026-12-01,2.5\n")
        report = server.health(self.db, {"db": "main"})
        self.assertIsNone(report["issue"])
        link = next(item for item in report["coverage"] if item["parent"] == "aqs_site")
        self.assertEqual(link["unused"], 0)
        self.assertEqual(link["references"], ["state", "county", "site"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM 顧客").fetchone(), (3,))

    def test_model_collision_keeps_original_and_rolls_back_earlier_ddl(self):
        self.db.execute("CREATE TABLE park (note TEXT)")
        self.db.execute("INSERT INTO park VALUES ('original')")
        self.db.commit()
        with self.assertRaises(sqlite3.OperationalError):
            database.install_models(self.db)
        self.assertEqual(self.db.execute("SELECT * FROM park").fetchone(), ("original",))
        self.assertIsNone(self.db.execute("SELECT 1 FROM sqlite_schema WHERE name='trial'").fetchone())
        self.assertEqual(database.table_groups(self.db), [])

    def test_inferred_plan_imports_four_related_files(self):
        files = list(database.EXAMPLE.glob("*.csv"))
        plan = explore.infer(sorted(files, reverse=True))
        config = self.root / "plan.json"
        for path in files:
            (self.root / path.name).write_bytes(path.read_bytes())
        config.write_text(json.dumps(plan), encoding="utf-8")
        database.import_batch(self.db, config)
        self.assertEqual(database.table_groups(self.db), [["商品", "訂單", "訂單明細", "顧客"]])
        details = next(t for t in plan["tables"] if t["name"] == "訂單明細")
        self.assertEqual(details["primary_key"], ["訂單編號", "商品編號"])
        self.assertEqual(len(details["foreign_keys"]), 2)

    def test_inference_checks_late_rows_and_retains_leading_zeroes(self):
        parent, child = self.root / "users.csv", self.root / "orders.csv"
        parent.write_text("id,name\n01,A\n02,B\n", encoding="utf-8")
        child.write_text("id,user_id\n1,01\n2,02\n3,02\n4,1\n", encoding="utf-8")
        output = self.root / "plan.json"
        self.cli("infer", child, parent, "-o", output)
        plan = json.loads(output.read_text(encoding="utf-8"))
        self.assertFalse(any(t.get("foreign_keys") for t in plan["tables"]))
        child.write_text("id,user_id\n1,01\n2,02\n3,02\n", encoding="utf-8")
        self.assertEqual(explore.infer([child, parent])["tables"][1]["foreign_keys"],
                         [dict(columns=["user_id"], table="users", references=["id"])])

    @unittest.skipUnless(find_spec("openpyxl"), "Excel support optional")
    def test_infer_excel_sheets_and_update(self):
        from openpyxl import Workbook
        file = self.root / "input.xlsx"
        book = Workbook()
        parent = book.active
        parent.title = "商品"
        parent.append(["商品編號", "品名"])
        parent.append(["01", "鋼筆"])
        child = book.create_sheet("訂單")
        child.append(["訂單編號", "商品編號"])
        child.append([1, "01"])
        child.append([2, "01"])
        book.save(file)
        config = self.root / "excel.json"
        self.cli("infer", file, "-o", config)
        database.import_batch(self.db, config)
        self.assertEqual(database.table_groups(self.db), [["商品", "訂單"]])
        parent.append(["02", "鉛筆"])
        book.save(file)
        self.assertEqual(database.merge(self.db, "商品", file, sheet="商品")["changed"], 1)

    def test_merge_snapshot_restore_and_inconsistent_input(self):
        database.import_batch(self.db, database.EXAMPLE / "設定.json")
        csv = "商品名稱,商品編號\n原子筆,P002\n新商品,P004\n"
        result = self.delta("商品", csv)
        self.assertEqual(result["changed"], 2)
        self.assertEqual(self.delta("商品", csv)["changed"], 0)
        self.assertIn(result["snapshot"], json.loads(self.cli("history")))
        self.assertEqual(json.loads(self.cli("changes", result["snapshot"], "商品")),
                         dict(added=1, updated=1, deleted=0))
        restored = self.root / "復原.sqlite3"
        self.cli("restore", result["snapshot"], restored)
        with closing(sqlite3.connect(restored)) as old:
            self.assertEqual(old.execute("SELECT 商品名稱 FROM 商品 WHERE 商品編號='P002'").fetchone(), ("鉛筆",))
            self.assertEqual(old.execute("SELECT count(*) FROM 商品").fetchone(), (3,))
        with self.assertRaises(subprocess.CalledProcessError):
            self.cli("restore", result["snapshot"], self.path)
        with self.assertRaises(ValueError):
            self.delta("商品", "商品編號,商品名稱\nP002,x\nP002,y\n")
        with self.assertRaises(sqlite3.IntegrityError):
            self.delta("訂單", "訂單編號,顧客編號,訂單日期\nA,001,d\nB,999,d\n")
        self.assertEqual(self.db.execute("SELECT count(*) FROM 商品").fetchone(), (4,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM 訂單").fetchone(), (3,))
        self.assertEqual(self.db.execute("SELECT 商品名稱 FROM 商品 WHERE 商品編號='P002'").fetchone(), ("原子筆",))
        self.assertEqual(self.db.execute("SELECT 匯入筆數 FROM 匯入清單 WHERE 資料表名='商品'").fetchone(), (3,))

    def test_live_fts_handles_composite_keys_and_restore(self):
        database.install_models(self.db)
        header = "school_id,school_year,name\n"
        self.delta("school_directory", header + "001,2025,臺北大學\n001,2026,臺北大學\n")
        self.cli("index-text", "school_directory")
        result = self.delta("school_directory", header + "001,2026,三峽大學\n002,2026,臺北大學\n")
        self.assertIn("三峽大學", self.cli("search", "school_directory", "三峽大"))
        self.assertEqual(len(explore.search(self.db, "school_directory", "臺北大").fetchall()), 2)
        self.db.execute("DELETE FROM school_directory WHERE school_id='002'")
        self.db.commit()
        self.assertEqual(explore.search(self.db, "school_directory", "臺北").fetchall(),
                         [("001", 2025, "臺北大學")])
        self.assertFalse(any(t["name"].startswith("lb_fts_") for t in database.catalog(self.db)["tables"]))
        restored = self.root / "previous.sqlite3"
        self.cli("restore", result["snapshot"], restored)
        with closing(sqlite3.connect(restored)) as old:
            self.assertEqual(len(explore.search(old, "school_directory", "臺北大").fetchall()), 2)

    def test_advisor_never_modifies_the_live_database(self):
        database.import_batch(self.db, database.EXAMPLE / "設定.json")
        report = json.loads(self.cli("advise", "SELECT 顧客編號 FROM 顧客 WHERE 顧客姓名='小禾'"))
        self.assertIn("顧客姓名", report["suggestions"][0]["sql"])
        self.assertIn("SEARCH", report["suggestions"][0]["plan"][0])
        self.assertEqual(explore.advise(self.db, "SELECT * FROM 顧客 WHERE 顧客編號='001'")["suggestions"], [])
        self.assertFalse(self.db.execute("SELECT name FROM sqlite_schema WHERE name GLOB 'lb_idx_*'").fetchall())
        with self.assertRaises(ValueError):
            explore.advise(self.db, "DELETE FROM 顧客")
