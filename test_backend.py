import base64
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path


class BackendTests(unittest.TestCase):
    def post_after_start(self, target, action, **payload):
        cmd = [sys.executable, "-X", "utf8", "-B", "server.py", "--api-only", "--db", target]
        with ThreadPoolExecutor(max_workers=1) as reader, subprocess.Popen(
            cmd, cwd=target.parent, stdout=subprocess.PIPE, encoding="utf-8"
        ) as process:
            try:
                url = reader.submit(process.stdout.readline).result(timeout=10).strip()
                self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/$")
                origin = url.rstrip("/")
                headers = {"Origin": origin, "Content-Type": "application/json"}
                with closing(HTTPConnection(origin.removeprefix("http://"), timeout=8)) as client:
                    client.request("POST", "/api/" + action, json.dumps(payload).encode(), headers)
                    response = client.getresponse()
                    result = json.loads(response.read())
                    self.assertEqual(response.status, 200, result)
                    return result
            finally:
                process.kill()
                process.wait(timeout=5)

    def test_api_only_import_survives_restart_on_selected_database(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        # 隔離程式目錄。即使 --db 失效，子程序也無法誤寫專案旁的正式庫。
        for name in ("server.py", "database.py", "explore.py", "ingest.py", "schema.sql"):
            shutil.copyfile(Path(__file__).with_name(name), root / name)
        target = root / "地端 測試.sqlite3"
        with closing(sqlite3.connect(target)) as db:
            db.executescript((root / "schema.sql").read_text(encoding="utf-8"))

        sources = {"站點.csv": "代碼,站名\n001,北站\n", "紀錄.csv": "序號,站點\nA,001\nB,001\n"}
        files = [{"name": name, "data": base64.b64encode(text.encode()).decode()}
                 for name, text in sources.items()]
        tables = [
            {"name": "紀錄", "file": "紀錄.csv", "primary_key": ["序號"], "foreign_keys": [
                {"columns": ["站點"], "table": "STATIONS", "references": ["代碼"]}]},
            {"name": "Stations", "file": "站點.csv", "primary_key": ["代碼"]},
        ]
        saved = self.post_after_start(target, "import", files=files, tables=tables, confirm=True)
        self.assertEqual(saved, {"batch": 1})
        with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM 紀錄").fetchone(), (2,))

        sql = "SELECT 代碼, 站名, 序號 FROM Stations JOIN 紀錄 ON 代碼 = 站點 ORDER BY 序號"
        data = self.post_after_start(target, "query", db="main", sql=sql)
        self.assertEqual(data["rows"], [["001", "北站", "A"], ["001", "北站", "B"]])


if __name__ == "__main__":
    unittest.main()
