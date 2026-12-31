"""Local-only operator commands. Never import from the application."""

import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(".snapshot")
DB = "chalcepi_automobile"
SHA = "c0a8de6d1a61a7f3fd8539efb22bd113f637786b57e0a19578521006b0a48e50"
COMPOSE = [
    "docker",
    "compose",
    "-f",
    "compose.snapshot.yml",
    "exec",
    "-T",
    "snapshot",
    "sh",
    "-ec",
]


def require(ok):
    if not ok:
        raise SystemExit("Snapshot validation failed. Stop and investigate locally.")


def run(data=b"", dump=False):
    command = (
        "mariadb-dump --skip-comments --hex-blob --order-by-primary --skip-lock-tables --routines --events --triggers --single-transaction"
        if dump
        else "mariadb --binary-mode --batch --skip-column-names --default-character-set=utf8mb4"
    )
    r = subprocess.run(
        [
            *COMPOSE,
            'export MYSQL_PWD="$(cat /run/secrets/root_password)"; exec '
            + command
            + " "
            + DB,
        ],
        input=data,
        capture_output=True,
        timeout=60,
    )
    if r.returncode:
        code = re.search(rb"ERROR \d+", r.stderr)
        raise SystemExit(code[0].decode() if code else "Local container command failed")
    return r.stdout


def rows(sql):
    return [line.split("\t") for line in run(sql.encode()).decode().splitlines()]


def inspect_dump():
    data = Path(DB + ".sql").read_bytes()
    require(hashlib.sha256(data).hexdigest() == SHA)
    raw = data.decode("utf8")
    # Only this exact reviewed phpMyAdmin export is accepted.
    stripped = re.sub(
        r"""'(?:\\.|''|[^'\\])*'|"(?:\\.|""|[^"\\])*" """.strip(), "?", raw, flags=re.S
    )
    stripped = re.sub(r"(?m)^--[^\n]*", "", stripped)
    stripped = re.sub(r"/\*!\d+ (SET [^;*]+)\*/", r"\1", stripped)
    tables = re.findall(r"CREATE TABLE \x60(\w+)\x60", stripped)
    require(len(set(tables)) == 30)
    counts = Counter(dict.fromkeys(tables, 0))
    for stmt in map(str.strip, stripped.split(";")):
        if not stmt:
            continue
        require(
            not re.search(
                r"(?i)\b(?:drop|delete|grant|revoke|truncate|definer|procedure|function|trigger|event|view|database|source|use|load_file|infile|outfile|dumpfile|prepare|execute|select|global|call|delimiter|directory|plugin|server)\b|\\|/\*",
                re.sub(r"ON DELETE (CASCADE|SET NULL|RESTRICT|NO ACTION)", "", stmt),
            )
        )
        if stmt in {"START TRANSACTION", "COMMIT"} or re.fullmatch(
            r"SET [\w@ =?]+", stmt
        ):
            continue
        match = re.match(
            r"(CREATE TABLE|ALTER TABLE|INSERT INTO) \x60(\w+)\x60\s", stmt
        )
        require(match and match[2] in tables)
        if match[1] == "INSERT INTO":
            values = stmt.split("VALUES", 1)[1]
            require(re.fullmatch(r"[\s(),0-9?.+NULL-]+", values))
            counts[match[2]] += values.count("(")
        elif match[1] == "CREATE TABLE":
            require("ENGINE=InnoDB" in stmt)
        else:
            require(re.match(r"\s*(ADD|MODIFY) ", stmt[match.end() :]))
    print("Reviewed tables, rows, SHA256", len(counts), sum(counts.values()), SHA)
    return data, counts


def verify(counts):
    require(sorted(counts) == sorted(t[0] for t in rows("SHOW TABLES")))
    for t, n in counts.items():
        require(int(rows(f"SELECT COUNT(*) FROM \x60{t}\x60")[0][0]) == n)
    fingerprint = hashlib.sha256(run(dump=True)).hexdigest()
    return dict(counts=counts, sha256=SHA, restored=fingerprint)


def main(action):
    data, counts = inspect_dump()
    baseline = ROOT / "baseline.json"
    if action == "inspect":
        return
    if action == "restore":
        require(not baseline.exists() and not rows("SHOW TABLES"))
        run(data)
        state = verify(counts)
        with baseline.open("x") as out:
            json.dump(state, out, sort_keys=True)
        print(rows("SELECT VERSION()"), state["restored"])
    elif action == "verify":
        require(json.loads(baseline.read_text()) == verify(counts))
        print("Original, schema and records match baseline")
    elif action == "profile":
        print(counts)
        print(
            rows(
                "SELECT status,count(*),count(make),count(model),count(year),count(mileage),count(fuel_type),count(transmission),count(engine_cc),count(color),count(vehicle_condition),sum(price>0) FROM sale_vehicles GROUP BY status"
            )
        )
        print(
            rows(
                "SELECT count(distinct make_model_id),count(distinct name),count(grade),count(year) FROM vehicle_models"
            )
        )
        print(
            rows(
                "SELECT table_type,count(*) FROM information_schema.tables WHERE table_schema=database() GROUP BY table_type"
            )
        )
    else:
        require(False)


if __name__ == "__main__":
    main(sys.argv[1])
