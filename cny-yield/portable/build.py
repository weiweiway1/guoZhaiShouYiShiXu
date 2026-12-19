"""Build a browser-only file, a loopback service, SQLite and a MySQL import."""

import csv
import gzip
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEST = ROOT / "artifact" / "release"
LIB = HERE / "vendor"
TITLE = "国债收益率时序预测系统"
TICKERS = ["3M", "6M", "1Y", "3Y", "5Y", "7Y", "10Y", "30Y"]


def read(p):
    return (HERE / p).read_text(encoding="utf8")


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def encode(v):
    if v is None:
        return "NULL"
    if isinstance(v, str):
        return "'" + v.replace("'", "''") + "'"
    return str(v)


def mysql_import(table, columns, rows):
    location = DEST / "mysql"
    location.mkdir(exist_ok=True)
    for f in (ROOT / "deploy/mysql/init").glob("*.sql"):
        shutil.copy(f, location)
    with (location / "03-market.sql").open("w", encoding="utf8") as f:
        f.write("SET NAMES utf8mb4;\nUSE cny_yield;\nSTART TRANSACTION;\n")
        for code, m in zip(TICKERS, [3, 6, 12, 36, 60, 84, 120, 360]):
            name = str(m) + "个月" if m < 12 else str(m // 12) + "年"
            f.write(f"INSERT IGNORE INTO maturity_dict VALUES ('{code}',{m},'{name}');\n")
        for a in range(0, len(rows), 400):
            vals = ["(" + ",".join(map(encode, row)) + ")" for row in rows[a : a + 400]]
            f.write(
                "INSERT IGNORE INTO "
                + table
                + " ("
                + ",".join("`" + c + "`" for c in columns)
                + ") VALUES\n"
                + ",\n".join(vals)
                + ";\n"
            )
        f.write("COMMIT;\n")


def export_evaluation(db):
    """Mirror the portable snapshot in a separate namespace from legacy model tables."""
    columns = {
        "config": "name VARCHAR(32) PRIMARY KEY, data JSON NOT NULL",
        "observations": "code VARCHAR(16), day DATE, values_json JSON NOT NULL, PRIMARY KEY(code,day)",
        "model_registry": (
            "model_id VARCHAR(32) PRIMARY KEY, artifact_path VARCHAR(128), "
            "window_l INT, horizons VARCHAR(32)"
        ),
        "experiment_record": "horizon INT PRIMARY KEY, metrics_json JSON NOT NULL",
        "test_predictions": "code VARCHAR(16), day DATE, results_json JSON NOT NULL, PRIMARY KEY(code,day)",
    }
    with (DEST / "mysql/04-evaluation.sql").open("w", encoding="utf8") as f:
        f.write(
            "-- Optional, import once into a clean database after the market tables.\n"
            "SET NAMES utf8mb4;\nUSE cny_yield;\n"
            "SET @previous_mode=@@SESSION.sql_mode;\n"
            "SET SESSION sql_mode='STRICT_TRANS_TABLES,NO_BACKSLASH_ESCAPES';\n"
        )
        for table, definition in columns.items():
            f.write(f"CREATE TABLE IF NOT EXISTS portable_{table} ({definition}) ENGINE=InnoDB;\n")
        f.write("START TRANSACTION;\n")
        for table in columns:
            rows = db.execute(f"SELECT * FROM {table}")
            while batch := rows.fetchmany(200):
                values = ["(" + ",".join(map(encode, row)) + ")" for row in batch]
                f.write(f"INSERT INTO portable_{table} VALUES\n" + ",\n".join(values) + ";\n")
        f.write("COMMIT;\nSET SESSION sql_mode=@previous_mode;\n")


def database(data):
    target = DEST / "service/market.sqlite"
    # Never replace a working snapshot until the entire build has succeeded.
    scratch = target.with_suffix(".sqlite.tmp")
    scratch.unlink(missing_ok=True)
    with closing(sqlite3.connect(scratch)) as db, db:
        db.executescript(
            """
        CREATE TABLE config (name TEXT PRIMARY KEY,data TEXT NOT NULL);
        CREATE TABLE observations (code TEXT,day TEXT,values_json TEXT,PRIMARY KEY(code,day)) WITHOUT ROWID;
        CREATE TABLE model_registry (model_id TEXT PRIMARY KEY,artifact_path TEXT,window_l INTEGER,horizons TEXT);
        CREATE TABLE experiment_record(horizon INTEGER PRIMARY KEY,metrics_json TEXT);
        CREATE TABLE test_predictions(code TEXT,day TEXT,results_json TEXT,PRIMARY KEY(code,day)) WITHOUT ROWID;
        """
        )
        db.execute(
            "CREATE TABLE yield_curve_daily(curve_type TEXT,trade_date TEXT,maturity_code TEXT,ytm REAL,chg_bp REAL,PRIMARY KEY(trade_date,maturity_code))"
        )
        rows = [
            ("CGB", r[0], code, r[i], round((r[i] - data["rows"][t - 1][i]) * 100, 2) if t else None)
            for t, r in enumerate(data["rows"])
            for i, code in enumerate(TICKERS, 1)
        ]
        db.executemany("INSERT INTO yield_curve_daily VALUES(?,?,?,?,?)", rows)
        db.execute("CREATE TABLE maturity_dict(code TEXT PRIMARY KEY,label TEXT)")
        db.executemany("INSERT INTO maturity_dict VALUES(?,?)", zip(TICKERS, data["labels"][1:]))
        mysql_import(
            "yield_curve_daily", ["curve_type", "trade_date", "maturity_code", "ytm", "chg_bp"], rows
        )
        catalog = dict(data, rows=[])
        mapping = {"curve": data["rows"]}
        db.executemany(
            "INSERT INTO observations VALUES(?,?,?)",
            ((k, r[0], dump(r)) for k, rs in mapping.items() for r in rs),
        )
        db.executemany(
            "INSERT INTO config VALUES(?,?)",
            [("title", dump(TITLE)), ("catalog", dump(catalog)), ("metrics", read("metrics.json"))],
        )
        db.execute("INSERT INTO model_registry VALUES(?, 'model.json',60,'1,5,10')", ("YC-60",))
        db.executemany(
            "INSERT INTO experiment_record VALUES(?,?)",
            [(m["h"], dump(m)) for m in json.loads(read("metrics.json"))["metrics"]],
        )
        with gzip.open(HERE / "test.csv.gz", "rt", encoding="utf8") as f:
            db.executemany(
                "INSERT INTO test_predictions VALUES(?,?,?)",
                ((r["i"], r["date"], dump(r)) for r in csv.DictReader(f)),
            )
        export_evaluation(db)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    scratch.replace(target)


def main():
    import sys

    service = DEST / "service"
    service.mkdir(parents=True, exist_ok=True)
    cells = list(csv.reader(read("curve.csv").strip().splitlines()))
    data = {"labels": cells[0], "rows": [[r[0], *map(float, r[1:])] for r in cells[1:]]}
    if "--ui" not in sys.argv:
        database(data)
    shutil.copy(HERE / "model.json", service)
    (service / "server.cjs").write_text(read("engine.js") + "\n" + read("server.cjs"), encoding="utf8")
    (service / "model-worker.cjs").write_text(
        "\n".join(read(n) for n in ["features.js", "inference.js", "worker.cjs"]), encoding="utf8"
    )
    for server in [True, False]:
        scripts = [
            (LIB / "dist/echarts.min.js").read_text(encoding="utf8"),
            "const SERVER=" + dump(server) + ";",
        ]
        if not server:
            scripts.extend(
                [
                    "const DATA=" + dump(data) + ";const MODEL=" + read("model.json") + ";",
                    *(read(n + ".js") for n in ["features", "inference", "engine"]),
                ]
            )
        scripts.extend(read(n + ".js") for n in ["ui", "market", "forecast", "app"])
        html = (
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data: blob:; connect-src '
            + ("'self'" if server else "'none'")
            + ';">\n<title>'
            + TITLE
            + "</title><style>"
            + read("style.css")
            + '</style></head><body>\n<div id="app"></div><dialog id="panel"></dialog><div role="status" id="toast"></div>\n<noscript>请启用浏览器的 JavaScript。</noscript>'
        )
        for s in scripts:
            html += "<script>" + s.replace("</script", "<\\/script") + "</script>"
        html += "</body></html>"
        out = service / "client.html" if server else DEST / "打开系统.html"
        out.write_text(html, encoding="utf8")
    for f in (HERE / "launchers").iterdir():
        if f.is_file():
            shutil.copy2(f, DEST / f.name)
    print(TITLE, DEST)


if __name__ == "__main__":
    main()
