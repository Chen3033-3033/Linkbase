import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path

import database
import ingest
import server


class KeyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.enterContext(closing(sqlite3.connect(self.root / "測試.sqlite3")))
        self.db.executescript(database.SCHEMA.read_text(encoding="utf-8"))

    def import_tables(self, *tables):
        config = self.root / "設定.json"
        config.write_text(json.dumps({"tables": tables}), encoding="utf-8")
        database.import_batch(self.db, config)

    def pair(self, parent_id, child_ref):
        (self.root / "parent.csv").write_text(f"id\n{parent_id}\n", encoding="utf-8")
        (self.root / "child.csv").write_text(f"seq,pid,weight\nA,{child_ref},1.25\n", encoding="utf-8")
        parent = {"name": "parent", "file": "parent.csv", "primary_key": ["id"]}
        child = {"name": "child", "file": "child.csv", "primary_key": ["seq"],
                 "types": {"weight": "REAL"}, "foreign_keys": [
                     {"table": "parent", "columns": ["pid"], "references": ["id"]}]}
        return parent, child

    def test_nested_foreign_keys_share_a_lookup_index(self):
        (self.root / "region.csv").write_text("area\n01\n", encoding="utf-8")
        (self.root / "station.csv").write_text("area,code\n01,A\n", encoding="utf-8")
        (self.root / "sample.csv").write_text("id,area,code\n1,01,A\n", encoding="utf-8")
        self.import_tables(
            {"name": "region", "file": "region.csv", "primary_key": ["area"]},
            {"name": "station", "file": "station.csv", "primary_key": ["area", "code"]},
            {"name": "sample", "file": "sample.csv", "primary_key": ["id"], "foreign_keys": [
                {"table": "region", "columns": ["area"], "references": ["area"]},
                {"table": "station", "columns": ["area", "code"], "references": ["area", "code"]},
            ]},
        )
        indexes = self.db.execute("SELECT name FROM pragma_index_list('sample') WHERE origin='c'").fetchall()
        self.assertEqual(len(indexes), 1)
        for condition in ("area='01'", "area='01' AND code='A'"):
            plan = self.db.execute("EXPLAIN QUERY PLAN SELECT id FROM sample WHERE " + condition).fetchone()
            self.assertIn("SEARCH", plan[3])
            self.assertIn(indexes[0][0], plan[3])
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO sample VALUES ('2','01','B')")

    def test_real_keys_cannot_round_distinct_identifiers_into_a_match(self):
        parent, child = self.pair(2**53, 2**53 + 1)
        parent["types"] = {"id": "REAL"}
        child["types"]["pid"] = "REAL"
        with self.assertRaises(ValueError):
            self.import_tables(parent, child)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM 匯入批次").fetchone(), (0,))

    def test_whitespace_keys_cannot_link_unidentified_records(self):
        for blank in ("\t", "\u3000"):
            with self.assertRaises(ValueError, msg=repr(blank)):
                self.import_tables(*self.pair(blank, blank))
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM 匯入批次").fetchone(), (0,))

    def test_python_autocommit_rolls_back_failed_batch_and_preserves_outer_work(self):
        self.db.isolation_level = None
        tables = self.pair("001", "999")
        with self.assertRaisesRegex(ValueError, "FOREIGN KEY"):
            self.import_tables(*tables)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM 匯入批次").fetchone(), (0,))
        self.assertIsNone(self.db.execute("SELECT name FROM sqlite_schema WHERE name = 'parent'").fetchone())
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO 匯入批次 DEFAULT VALUES")
        with self.assertRaisesRegex(ValueError, "交易"):
            self.import_tables(*tables)
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM 匯入批次").fetchone(), (1,))
        self.db.rollback()

    def test_link_uses_declared_parent_name_and_keeps_real_measurement(self):
        parent, child = self.pair("001", "001")
        child["foreign_keys"][0]["table"] = "PARENT"
        self.import_tables(parent, child)
        links = server.schema(self.db, {"db": "main"})["links"]
        self.assertIn({"child": "child", "parent": "parent",
                       "columns": ["pid"], "references": ["id"]}, links)
        row = self.db.execute("SELECT id, weight FROM parent JOIN child ON id = pid").fetchone()
        self.assertEqual(row, ("001", 1.25))

    def test_repeated_relation_is_rejected_before_creating_duplicate_indexes(self):
        parent, child = self.pair("001", "001")
        child["foreign_keys"] *= 2
        with self.assertRaisesRegex(ValueError, "重複參照"):
            self.import_tables(parent, child)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM 匯入清單").fetchone(), (0,))

    @unittest.skipUnless(find_spec("openpyxl"), "Excel 測試需要 openpyxl")
    def test_excel_text_matches_preview(self):
        from openpyxl import Workbook

        path = self.root / "名單.xlsx"
        with closing(Workbook()) as book:
            book.active.title = "名單"
            book.active.append(["id", "flag", "value"])
            book.active.append(["A", True, 1e-11])
            book.active.append(["B", False, 2e-11])
            book.save(path)
        preview = ingest.preview_file(path)[0]["rows"]
        self.import_tables({"name": "名單", "file": path.name, "sheet": "名單", "primary_key": ["id"]})
        stored = self.db.execute("SELECT id, flag, value FROM 名單 ORDER BY id")
        self.assertEqual([list(row) for row in stored], preview)


if __name__ == "__main__":
    unittest.main()
