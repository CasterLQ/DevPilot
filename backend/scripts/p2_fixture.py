"""Local, persisted GitHub protocol fixture with independent per-operation POST counts."""

import argparse
import json
import re
import socket
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from p2_lifecycle import watch_owner


def main():
    watch_owner()
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    database = args.directory / "remote.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE issues(number INTEGER PRIMARY KEY AUTOINCREMENT,operation_id TEXT,payload TEXT);"
            "CREATE TABLE requests(operation_id TEXT,method TEXT);"
            "CREATE TABLE controls(key TEXT PRIMARY KEY,value TEXT);"
        )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, status, data):
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            path = urlsplit(self.path).path
            if path == "/_control":
                with sqlite3.connect(database) as conn:
                    for key, value in data.items():
                        conn.execute(
                            "INSERT OR REPLACE INTO controls VALUES (?,?)", (key, json.dumps(value))
                        )
                return self.respond(200, {"ok": True})
            match = re.fullmatch(r"/repos/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues", path)
            marker = re.search(r"<!-- devpilot-operation:([^ ]+) -->", data.get("body", ""))
            if not match or not marker or set(data) != {"title", "body"}:
                return self.respond(422, {"message": "Invalid fixed Issue payload"})
            operation = marker[1]
            with sqlite3.connect(database) as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("INSERT INTO requests VALUES (?, 'POST')", (operation,))
                cursor = conn.execute(
                    "INSERT INTO issues(operation_id,payload) VALUES (?,?)",
                    (operation, json.dumps(data)),
                )
                number = cursor.lastrowid
                issue = {
                    **data,
                    "number": number,
                    "html_url": f"https://github.com/{match[1]}/issues/{number}",
                }
                conn.execute(
                    "UPDATE issues SET payload=? WHERE number=?", (json.dumps(issue), number)
                )
                control = conn.execute(
                    "SELECT value FROM controls WHERE key='drop_response'"
                ).fetchone()
            if control and json.loads(control[0]):
                self.close_connection = True
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
            self.respond(201, issue)

        def do_GET(self):
            path = urlsplit(self.path).path
            with sqlite3.connect(database) as conn:
                if path == "/_stats":
                    counts = dict(
                        conn.execute(
                            "SELECT operation_id,COUNT(*) FROM requests WHERE method='POST' GROUP BY operation_id"
                        )
                    )
                    return self.respond(
                        200,
                        {
                            "post_counts": counts,
                            "issues": [
                                json.loads(r[0])
                                for r in conn.execute("SELECT payload FROM issues ORDER BY number")
                            ],
                        },
                    )
                match = re.fullmatch(r"/repos/[^/]+/[^/]+/issues(?:/(\d+))?", path)
                if not match:
                    return self.respond(404, {})
                conn.execute("INSERT INTO requests VALUES ('read','GET')")
                hidden = conn.execute(
                    "SELECT value FROM controls WHERE key='hide_issues'"
                ).fetchone()
                if hidden and json.loads(hidden[0]):
                    return self.respond(200, [])
                if match[1]:
                    row = conn.execute(
                        "SELECT payload FROM issues WHERE number=?", (int(match[1]),)
                    ).fetchone()
                    return self.respond(200 if row else 404, json.loads(row[0]) if row else {})
                return self.respond(
                    200,
                    [
                        json.loads(r[0])
                        for r in conn.execute(
                            "SELECT payload FROM issues ORDER BY number DESC LIMIT 100"
                        )
                    ],
                )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    (args.directory / "fixture-ready.json").write_text(
        json.dumps({"url": f"http://127.0.0.1:{server.server_port}"}), encoding="utf-8"
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
