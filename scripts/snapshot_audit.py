"""Operator-only metadata inventory. Never export data or credentials."""

import json
import re

from snapshot_admin import DB, ROOT, require, rows, run


def inventory():
    counts = json.loads((ROOT / "baseline.json").read_text())["counts"]
    fields = {
        "columns": "table_name,column_name,column_type,is_nullable,extra FROM information_schema.columns WHERE table_schema=database() ORDER BY table_name,ordinal_position",
        "indexes": "table_name,index_name,non_unique,seq_in_index,column_name,index_type FROM information_schema.statistics WHERE table_schema=database() ORDER BY table_name,index_name,seq_in_index",
        "relationships": "table_name,column_name,referenced_table_name,referenced_column_name FROM information_schema.key_column_usage WHERE table_schema=database() AND referenced_table_name IS NOT NULL ORDER BY table_name,column_name",
    }
    result = {k: rows("SELECT " + v) for k, v in fields.items()}
    for t in ["views", "routines", "triggers", "events"]:
        key = {
            "routines": "routine_schema",
            "events": "event_schema",
            "triggers": "trigger_schema",
        }.get(t, "table_schema")
        require(
            rows(f"SELECT count(*) FROM information_schema.{t} WHERE {key}=database()")
            == [["0"]]
        )
    result["counts"] = counts
    (ROOT / "inventory.json").write_text(json.dumps(result, indent=2))
    print("columns, index components, relationships", *[len(result[k]) for k in fields])
    print(result["relationships"])
    # Only bounded catalogue attributes. No free text, money or identifiers.
    for row in rows(
        "SELECT make,model,year,fuel_type,transmission,color,vehicle_condition,engine_cc FROM sale_vehicles WHERE status='available' ORDER BY id LIMIT 5"
    ):
        print(
            [
                x if re.fullmatch(r"[A-Za-z0-9 .+/-]{1,30}", x) else "unverified"
                for x in row
            ]
        )
    print(
        rows(
            "SELECT SUM(mileage>0),COUNT(DISTINCT make),COUNT(DISTINCT model),COUNT(DISTINCT CONCAT(make,model,year)) FROM sale_vehicles"
        )
    )


def grant():
    pwd = (ROOT / "reader").read_text()
    require(re.fullmatch("[a-f0-9]{64}", pwd))
    require(not rows("SELECT 1 FROM mysql.user WHERE user='catalog_reader'"))
    run(
        f"""CREATE USER 'catalog_reader'@'%' IDENTIFIED BY '{pwd}' WITH MAX_USER_CONNECTIONS 5;
    GRANT SELECT(make,model,year,fuel_type,transmission,engine_cc,color,vehicle_condition,status) ON {DB}.sale_vehicles TO 'catalog_reader'@'%';""".encode()
    )


if __name__ == "__main__":
    inventory()


def permissions():
    from secrets import token_hex

    import pymysql

    schema = "permission_probe_" + token_hex(6)
    user = "'catalog_reader'@'%'"
    run(
        f"CREATE DATABASE {schema}; CREATE TABLE {schema}.probe (id int); GRANT SELECT(id) ON {schema}.probe TO {user};".encode()
    )
    try:
        with (
            pymysql.connect(
                host="127.0.0.1",
                port=3309,
                user="catalog_reader",
                password=(ROOT / "reader").read_text(),
                database=schema,
                connect_timeout=3,
            ) as db,
            db.cursor() as cur,
        ):
            cur.execute("SELECT id FROM probe")
            for stmt in (
                "INSERT INTO probe VALUES(1)",
                "UPDATE probe SET id=2",
                "DELETE FROM probe",
                "CREATE TABLE extra(id int)",
                "ALTER TABLE probe ADD n int",
                "DROP TABLE probe",
                "TRUNCATE TABLE probe",
            ):
                try:
                    cur.execute(stmt)
                except pymysql.MySQLError as e:
                    require(e.args[0] in {1142, 1143, 1044})
                    print(stmt.split()[0], "denied", e.args[0])
                else:
                    require(False)
    finally:
        run(
            f"REVOKE SELECT(id) ON {schema}.probe FROM {user}; DROP DATABASE {schema};".encode()
        )
    grants = rows("SHOW GRANTS FOR " + user)
    require(
        len(grants) == 2
        and any(g[0].startswith("GRANT USAGE ON *.*") for g in grants)
        and any(
            g[0].startswith("GRANT SELECT (") and "sale_vehicles" in g[0]
            for g in grants
        )
    )
    print("Only USAGE and catalogue column SELECT remain")
