import json
import sqlite3
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from core.config import DATABASE, DATA_DIR


HOST = "127.0.0.1"
PORT = 5000


def json_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def get_tables():
    with sqlite3.connect(DATABASE) as db:
        rows = db.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()
    return [row[0] for row in rows]


def get_table_data(table_name):
    tables = get_tables()

    if table_name not in tables:
        raise ValueError("Tabel tidak ditemukan.")

    # Nama tabel hanya boleh berasal dari daftar tabel SQLite.
    with sqlite3.connect(DATABASE) as db:
        db.row_factory = sqlite3.Row

        columns = db.execute(
            f'PRAGMA table_info("{table_name}")'
        ).fetchall()

        rows = db.execute(
            f'SELECT * FROM "{table_name}"'
        ).fetchall()

    return {
        "name": table_name,
        "columns": [row["name"] for row in columns],
        "rows": [
            {
                key: json_value(value)
                for key, value in dict(row).items()
            }
            for row in rows
        ],
        "count": len(rows),
    }


def get_files():
    files = []

    if DATA_DIR.exists():
        for path in sorted(DATA_DIR.rglob("*")):
            if not path.is_file():
                continue

            try:
                files.append({
                    "name": str(path.relative_to(DATA_DIR)),
                    "size": path.stat().st_size,
                    "extension": path.suffix or "(tanpa ekstensi)",
                })
            except OSError:
                continue

    return files


PAGE = r"""
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SundAi Data Center</title>
<style>
:root {
    color-scheme: dark;
    --bg: #10151d;
    --panel: #192330;
    --panel2: #202d3c;
    --text: #e7edf5;
    --muted: #9aabba;
    --line: #334354;
    --accent: #65b8ff;
}
* { box-sizing: border-box; }
body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font: 14px system-ui, sans-serif;
}
header {
    padding: 20px;
    background: var(--panel);
    border-bottom: 1px solid var(--line);
}
header h1 { margin: 0 0 5px; font-size: 22px; }
header p { margin: 0; color: var(--muted); }
main { padding: 16px; max-width: 1500px; margin: auto; }
.stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
    gap: 10px;
    margin-bottom: 16px;
}
.stat, .panel {
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 14px;
}
.stat strong {
    display: block;
    font-size: 24px;
    color: var(--accent);
}
.stat span { color: var(--muted); }
.layout {
    display: grid;
    grid-template-columns: 220px minmax(0, 1fr);
    gap: 14px;
}
nav button {
    width: 100%;
    padding: 12px;
    margin-bottom: 7px;
    text-align: left;
    color: var(--text);
    background: var(--panel2);
    border: 1px solid var(--line);
    border-radius: 7px;
    font-size: 14px;
}
button { cursor: pointer; min-height: 44px; }
button:hover, button.active {
    border-color: var(--accent);
    color: var(--accent);
}
.toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin: 12px 0;
}
input {
    flex: 1;
    min-width: 180px;
    padding: 12px;
    color: var(--text);
    background: var(--bg);
    border: 1px solid var(--line);
    border-radius: 7px;
    font-size: 14px;
}
.table-wrap { overflow: auto; max-height: 70vh; }
table {
    border-collapse: collapse;
    width: 100%;
    min-width: 600px;
}
th, td {
    padding: 10px;
    border-bottom: 1px solid var(--line);
    border-right: 1px solid var(--line);
    text-align: left;
    vertical-align: top;
    overflow-wrap: anywhere;
    max-width: 520px;
}
th {
    position: sticky;
    top: 0;
    background: var(--panel2);
    z-index: 1;
}
td pre {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    max-height: 350px;
    overflow: auto;
    margin: 0;
    font: inherit;
}
.muted { color: var(--muted); }
#message { color: var(--muted); margin: 12px 0; }
@media(max-width: 650px) {
    .layout { grid-template-columns: 1fr; }
    nav { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
    nav button { margin: 0; }
}
</style>
</head>
<body>
<header>
    <h1>SundAi Data Center</h1>
    <p>Database lokal · Read-only · Port 5000</p>
</header>
<main>
    <section class="stats">
        <div class="stat"><strong id="tableCount">-</strong><span>Tabel</span></div>
        <div class="stat"><strong id="articleCount">-</strong><span>Artikel</span></div>
        <div class="stat"><strong id="eventCount">-</strong><span>Aktivitas belajar</span></div>
        <div class="stat"><strong id="rejectedCount">-</strong><span>Ditolak</span></div>
    </section>

    <div class="layout">
        <nav class="panel">
            <h3>Database</h3>
            <div id="tableButtons">Memuat tabel...</div>
            <hr style="border-color:var(--line)">
            <button onclick="showFiles()">File folder data</button>
            <button onclick="loadStats()">Muat ulang statistik</button>
        </nav>

        <section class="panel">
            <h2 id="title">Memuat database...</h2>
            <p id="description" class="muted"></p>
            <div class="toolbar">
                <input id="filter" aria-label="Cari isi data"
                       placeholder="Cari dalam data yang ditampilkan..."
                       oninput="renderRows()">
                <button onclick="refreshCurrent()">Muat ulang</button>
            </div>
            <div id="message">Menghubungkan ke database...</div>
            <div class="table-wrap">
                <table id="dataTable"></table>
            </div>
        </section>
    </div>
</main>
<script>
let currentData = null;
let currentView = "tables";

async function api(path) {
    const response = await fetch(path);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Permintaan gagal");
    return data;
}

function cellValue(value) {
    if (value === null) return "NULL";
    if (typeof value === "object") return JSON.stringify(value);
    return String(value);
}

async function loadStats() {
    try {
        const data = await api("/api/stats");
        document.getElementById("tableCount").textContent = data.tables;
        document.getElementById("articleCount").textContent =
            data.articles ?? "-";
        document.getElementById("eventCount").textContent =
            data.learning_events ?? "-";
        document.getElementById("rejectedCount").textContent =
            data.rejected_articles ?? "-";
    } catch (error) {
        document.getElementById("message").textContent = error.message;
    }
}

async function loadTables() {
    currentView = "tables";
    try {
        const data = await api("/api/tables");
        const holder = document.getElementById("tableButtons");
        holder.replaceChildren();

        for (const name of data.tables) {
            const button = document.createElement("button");
            button.textContent = name;
            button.onclick = () => loadTable(name);
            holder.appendChild(button);
        }

        document.getElementById("tableCount").textContent =
            data.tables.length;

        if (data.tables.length) await loadTable(data.tables[0]);
    } catch (error) {
        document.getElementById("message").textContent = error.message;
    }
}

async function loadTable(name) {
    currentView = "table";
    document.getElementById("filter").value = "";
    document.getElementById("title").textContent = name;

    try {
        currentData = await api(
            "/api/table?name=" + encodeURIComponent(name)
        );

        document.getElementById("description").textContent =
            currentData.count + " baris · " +
            currentData.columns.length + " kolom";

        document.getElementById("message").textContent =
            "Seluruh isi tabel ditampilkan.";

        renderRows();
    } catch (error) {
        document.getElementById("message").textContent = error.message;
    }
}

function renderRows() {
    if (!currentData) return;

    const table = document.getElementById("dataTable");
    table.replaceChildren();

    const query = document.getElementById("filter").value.toLowerCase();
    const head = document.createElement("tr");

    for (const column of currentData.columns) {
        const th = document.createElement("th");
        th.textContent = column;
        head.appendChild(th);
    }

    const thead = document.createElement("thead");
    thead.appendChild(head);
    table.appendChild(thead);

    const tbody = document.createElement("tbody");
    let visible = 0;

    for (const row of currentData.rows) {
        const values = currentData.columns.map(
            column => cellValue(row[column])
        );

        if (query && !values.join(" ").toLowerCase().includes(query))
            continue;

        const tr = document.createElement("tr");

        for (const value of values) {
            const td = document.createElement("td");
            const pre = document.createElement("pre");
            pre.textContent = value;
            td.appendChild(pre);
            tr.appendChild(td);
        }

        tbody.appendChild(tr);
        visible++;
    }

    table.appendChild(tbody);
    document.getElementById("message").textContent =
        visible + " dari " + currentData.count + " baris ditampilkan.";
}

async function showFiles() {
    currentView = "files";
    currentData = null;
    document.getElementById("title").textContent = "File folder data";
    document.getElementById("description").textContent =
        "Daftar file di folder data SundAi";
    document.getElementById("filter").value = "";

    try {
        const data = await api("/api/files");
        const table = document.getElementById("dataTable");
        table.replaceChildren();

        const head = document.createElement("tr");
        for (const name of ["Nama file", "Ukuran (byte)", "Ekstensi"]) {
            const th = document.createElement("th");
            th.textContent = name;
            head.appendChild(th);
        }
        table.appendChild(head);

        for (const file of data.files) {
            const tr = document.createElement("tr");
            for (const value of [file.name, file.size, file.extension]) {
                const td = document.createElement("td");
                td.textContent = value;
                tr.appendChild(td);
            }
            table.appendChild(tr);
        }

        document.getElementById("message").textContent =
            data.files.length + " file ditemukan.";
    } catch (error) {
        document.getElementById("message").textContent = error.message;
    }
}

function refreshCurrent() {
    if (currentView === "files") return showFiles();
    if (currentData) return loadTable(currentData.name);
    return loadTables();
}

loadStats();
loadTables();
</script>
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    def send_json(self, data, status=200):
        body = json.dumps(
            data, ensure_ascii=False, default=json_value
        ).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)

        try:
            if parsed.path == "/":
                body = PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header(
                    "Content-Type", "text/html; charset=utf-8"
                )
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/tables":
                self.send_json({"tables": get_tables()})
                return

            if parsed.path == "/api/table":
                name = parse_qs(parsed.query).get("name", [""])[0]
                self.send_json(get_table_data(name))
                return

            if parsed.path == "/api/files":
                self.send_json({"files": get_files()})
                return

            if parsed.path == "/api/stats":
                tables = get_tables()
                result = {"tables": len(tables)}

                with sqlite3.connect(DATABASE) as db:
                    db.row_factory = sqlite3.Row

                    for table, column in (
                        ("articles", "articles"),
                        ("learning_events", "learning_events"),
                    ):
                        if table in tables:
                            result[column] = db.execute(
                                f'SELECT COUNT(*) FROM "{table}"'
                            ).fetchone()[0]

                    if "learning_events" in tables:
                        columns = {
                            row["name"]
                            for row in db.execute(
                                'PRAGMA table_info("learning_events")'
                            )
                        }
                        if "articles_rejected" in columns:
                            result["rejected_articles"] = db.execute(
                                "SELECT COALESCE(SUM(articles_rejected), 0) "
                                "FROM learning_events"
                            ).fetchone()[0]

                self.send_json(result)
                return

            self.send_json({"error": "Endpoint tidak ditemukan."}, 404)

        except ValueError as error:
            self.send_json({"error": str(error)}, 404)
        except Exception as error:
            self.send_json({
                "error": f"{type(error).__name__}: {error}"
            }, 500)

    def do_POST(self):
        self.send_json({"error": "Dashboard hanya bisa dibaca."}, 405)

    def do_PUT(self):
        self.send_json({"error": "Dashboard hanya bisa dibaca."}, 405)

    def do_DELETE(self):
        self.send_json({"error": "Dashboard hanya bisa dibaca."}, 405)

    def log_message(self, format, *args):
        print("[DATA] " + (format % args))


def serve_dashboard():
    if not DATABASE.exists():
        raise FileNotFoundError(
            f"Database tidak ditemukan: {DATABASE}"
        )

    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)

    print("=" * 45)
    print("SUNDAI DATA CENTER")
    print("Database :", DATABASE)
    print("Alamat   : http://127.0.0.1:5000")
    print("Mode     : READ ONLY")
    print("Tekan CTRL+C untuk berhenti.")
    print("=" * 45)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[DATA] Server dihentikan.")
    finally:
        server.server_close()
