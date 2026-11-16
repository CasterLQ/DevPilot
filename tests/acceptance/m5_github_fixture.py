"""Persistent loopback GitHub fixture; never connects to GitHub or loads real tokens."""

import json
import re
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DB = Path("/state/github.sqlite")
DB.parent.mkdir(parents=True, exist_ok=True)
with sqlite3.connect(DB) as conn:
    conn.executescript("""
      CREATE TABLE IF NOT EXISTS issue(number INTEGER PRIMARY KEY AUTOINCREMENT,operation TEXT,title TEXT,body TEXT,repo TEXT);
      CREATE TABLE IF NOT EXISTS calls(operation TEXT NOT NULL,method TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS behavior(operation TEXT PRIMARY KEY,mode TEXT NOT NULL);
    """)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data, status=200):
        wire = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(wire)))
        self.end_headers()
        try:
            self.wfile.write(wire)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))

    def do_POST(self):
        data = self.body()
        with sqlite3.connect(DB) as conn:
            if self.path == "/control":
                conn.execute(
                    "INSERT OR REPLACE INTO behavior VALUES (?,?)",
                    (data["operation"], data["mode"]),
                )
                conn.commit()
                return self.send({"ok": True})
            match = re.fullmatch(r"/repos/([^/]+/[^/]+)/issues", self.path)
            if not match:
                return self.send({}, 404)
            operation = re.search(r"<!-- devpilot-operation:([^ ]+) -->", data["body"])[1]
            conn.execute("INSERT INTO calls VALUES (?,'POST')", (operation,))
            row = conn.execute(
                "SELECT mode FROM behavior WHERE operation=?", (operation,)
            ).fetchone()
            mode = row[0] if row else "normal"
            if mode == "reject":
                conn.commit()
                return self.send({}, 422)
            number = conn.execute(
                "INSERT INTO issue(operation,title,body,repo) VALUES (?,?,?,?)",
                (operation, data["title"], data["body"], match[1]),
            ).lastrowid
            conn.commit()
        if mode == "block_after":
            time.sleep(12)
        if mode in {"lost", "hidden"}:
            self.close_connection = True
            return
        self.send(
            {
                "number": number,
                "title": data["title"],
                "body": data["body"],
                "html_url": f"https://github.com/{match[1]}/issues/{number}",
            },
            201,
        )

    def do_GET(self):
        with sqlite3.connect(DB) as conn:
            conn.row_factory = sqlite3.Row
            if self.path == "/counts":
                return self.send(
                    [
                        dict(r)
                        for r in conn.execute(
                            "SELECT operation,COUNT(*) AS posts FROM calls WHERE method='POST' GROUP BY operation"
                        )
                    ]
                )
            if self.path == "/health":
                return self.send({"ok": True})
            match = re.fullmatch(
                r"/repos/([^/]+/[^/]+)/issues(?:/(\d+)|\?state=all&per_page=100)?", self.path
            )
            if not match:
                return self.send({}, 404)
            rows = conn.execute(
                "SELECT * FROM issue WHERE repo=? ORDER BY number DESC LIMIT 100", (match[1],)
            ).fetchall()
            result = []
            for row in rows:
                hidden = conn.execute(
                    "SELECT mode FROM behavior WHERE operation=?", (row["operation"],)
                ).fetchone()
                if hidden and hidden[0] in {"hidden", "block_after"}:
                    continue
                result.append(
                    {
                        "number": row["number"],
                        "title": row["title"],
                        "body": row["body"],
                        "html_url": f"https://github.com/{row['repo']}/issues/{row['number']}",
                    }
                )
            if match[2]:
                found = next((r for r in result if r["number"] == int(match[2])), None)
                return self.send(found or {}, 200 if found else 404)
            self.send(result)


# The Docker host publishes this only on loopback; Java shares the container namespace.
ThreadingHTTPServer(("0.0.0.0", 39090), Handler).serve_forever()
