"""Explain SQLite's chosen plan and suggest verified candidate indexes."""

import re
import sqlite3
import time
from contextlib import closing

import storage


def identifier(value):
    return '"' + value.replace('"', '""') + '"'


def candidates(statement, table, columns):
    # Advisory rules intentionally cover simple, unquoted single-table SELECTs.
    scrubbed = re.sub(r"'(?:''|[^'])*'|--[^\n]*|/\*[\s\S]*?\*/", " ", statement)
    sources = re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]\w*)", scrubbed, re.I)
    if [name.lower() for name in sources] != [table] or len(re.findall(r"\bSELECT\b", scrubbed, re.I)) != 1:
        return []
    names = {name.lower() for name in columns if name.lower() != "id"}
    filter_part = re.search(r"\bWHERE\b(.*?)(?:\b(?:ORDER|GROUP|LIMIT)\b|$)", scrubbed, re.I | re.S)
    equal, ranges = [], []
    if filter_part:
        for name, operator in re.findall(r"\b([a-z_]\w*)\s*(=|<=|>=|<|>|\bBETWEEN\b)", filter_part[1], re.I):
            name = name.lower()
            group = equal if operator == "=" else ranges
            if name in names and name not in group:
                group.append(name)
    order = re.search(r"\bORDER\s+BY\s+(?:[a-z_]\w*\.)?([a-z_]\w*)", scrubbed, re.I)
    ordered = [order[1].lower()] if order and order[1].lower() in names else []
    fields = list(dict.fromkeys(equal + ranges[:1] + ordered))[:3]
    return fields


def recommendations(db, statement, plan):
    suggestions = []
    for table in storage.TABLES:
        if not any(re.match(r"SCAN\s+" + table + r"\b", row[-1], re.I) for row in plan["rows"]):
            continue
        schema = storage.inspect_table(db, table)
        fields = candidates(statement, table, [column["name"] for column in schema["columns"]])
        if not fields or any(index["fields"][:len(fields)] == fields for index in schema["indexes"]):
            continue
        name = "idx_nav_" + table + "_" + "_".join(fields)
        ddl = f"CREATE INDEX {identifier(name)} ON {identifier(table)} ({', '.join(map(identifier, fields))})"
        with closing(sqlite3.connect(":memory:")) as trial:
            try:
                trial.execute(schema["ddl"])
                indexes = db.execute(
                    "SELECT sql FROM sqlite_schema WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (table,))
                for index in indexes:
                    trial.execute(index[0])
                before = [row[-1] for row in trial.execute("EXPLAIN QUERY PLAN " + statement)]
                trial.execute(ddl)
                after = [row[-1] for row in trial.execute("EXPLAIN QUERY PLAN " + statement)]
            except sqlite3.Error:
                continue
        if before != after and any(name in detail for detail in after):
            suggestions.append({"table": table, "columns": fields, "sql": ddl + ";", "before": before, "after": after})
    return suggestions


def analyze(db, statement):
    plan = storage.run_sql(db, statement, explain=True)
    execution = {}
    start = time.perf_counter()
    try:
        result = storage.run_sql(db, statement)
        execution = {"rows": len(result["rows"]), "truncated": result["truncated"]}
    except sqlite3.Error as error:
        execution["error"] = storage.format_error(error)
    execution["ms"] = round((time.perf_counter() - start) * 1000, 3)
    return {"plan": plan, "execution": execution, "recommendations": recommendations(db, statement, plan),
            "planner": "SQLite cost-based"}


def refresh(db):
    db.execute("PRAGMA analysis_limit = 400")
    deadline = time.monotonic() + 4
    db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    try:
        with storage.transaction(db):
            for table in storage.TABLES:
                db.execute("ANALYZE " + table)
    finally:
        db.set_progress_handler(None, 0)
    return {"tables": len(storage.TABLES), "analysis_limit": 400}
