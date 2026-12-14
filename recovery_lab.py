#!/usr/bin/env python3
"""Run a local SQLite recovery drill or query its active database."""

import argparse
import csv
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from time import perf_counter
from typing import Optional


SENSORS = ("cold-room-01", "cold-room-02", "loading-dock-01")
TARGET_SENSOR = "cold-room-02"
LIVE_DB = "live.sqlite"
RECOVERED_DB = "recovered.sqlite"
SCHEMA = """
CREATE TABLE sensors (sensor_id TEXT PRIMARY KEY);
CREATE TABLE readings (
    sensor_id TEXT NOT NULL REFERENCES sensors (sensor_id),
    observed_at TEXT NOT NULL,
    journal_seq INTEGER NOT NULL UNIQUE,
    temperature_tenths_c INTEGER NOT NULL,
    PRIMARY KEY (sensor_id, observed_at)
);
"""


@dataclass(frozen=True)
class Event:
    seq: int
    kind: str
    at_utc: str
    sensor_id: str
    temperature_tenths_c: Optional[int] = None


def fixture():
    start = datetime(2026, 12, 14, 14, 0, tzinfo=timezone.utc)
    rows = [
        ("reading", minute, sensor, base + minute % 3)
        for minute in range(8)
        for sensor, base in zip(SENSORS, (41, 37, 158))
    ]
    rows.append(("bad_deploy", 8, TARGET_SENSOR, None))
    rows.extend([
        ("reading", 9, SENSORS[0], 44),
        ("reading", 9, SENSORS[1], 39),
        ("reading", 9, SENSORS[2], 161),
        ("reading", 10, SENSORS[1], 40),
    ])
    return [
        Event(seq, kind, (start + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ"), sensor, temp)
        for seq, (kind, minute, sensor, temp) in enumerate(rows, start=1)
    ]


def read_only(path):
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def backup(source, destination):
    with closing(read_only(source)) as original, closing(sqlite3.connect(destination)) as copy:
        original.backup(copy)


def append_events(journal_path, events):
    with journal_path.open("a", encoding="utf-8") as journal:
        for event in events:
            journal.write(json.dumps(asdict(event), separators=(",", ":")) + "\n")


def reading_values(event):
    return event.sensor_id, event.at_utc, event.seq, event.temperature_tenths_c


def insert_readings(db, events):
    db.executemany(
        "INSERT INTO readings (sensor_id, observed_at, journal_seq, temperature_tenths_c) VALUES (?, ?, ?, ?)",
        (reading_values(event) for event in events),
    )


def write_readings(path, events):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        insert_readings(db, events)


def verify_readings(path, expected_events):
    expected = sorted(reading_values(event) for event in expected_events)
    with closing(read_only(path)) as db:
        actual = db.execute("""
            SELECT sensor_id, observed_at, journal_seq, temperature_tenths_c
            FROM readings ORDER BY sensor_id, observed_at
        """).fetchall()
        if actual != expected:
            raise RuntimeError(f"{path.name} differs from the expected set of readings")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError(f"SQLite integrity check failed for {path.name}")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise RuntimeError(f"Foreign key check failed for {path.name}")


def set_active(run_dir, filename):
    pending = run_dir / "active-db.tmp"
    pending.write_text(filename + "\n", encoding="utf-8")
    pending.replace(run_dir / "active-db.txt")


def active_db(run_dir):
    filename = (run_dir / "active-db.txt").read_text(encoding="utf-8").strip()
    if filename not in (LIVE_DB, RECOVERED_DB):
        raise ValueError("Unexpected active database filename")
    return run_dir / filename


def query(path):
    sql = Path(__file__).with_name("queries.sql").read_text(encoding="utf-8")
    with closing(read_only(path)) as db:
        rows = db.execute(sql)
        return [tuple(column[0] for column in rows.description), *rows.fetchall()]


def snapshot(run_dir, name, path):
    report = query(path)
    with (run_dir / f"{name}.csv").open("w", encoding="utf-8", newline="") as file:
        csv.writer(file, lineterminator="\n").writerows(report)
    return {row[0]: row[1] for row in report[1:]}


def restore(run_dir, cutoff_seq):
    journal_path = run_dir / "journal.jsonl"
    events = [Event(**json.loads(line)) for line in journal_path.read_text(encoding="utf-8").splitlines()]
    if [event.seq for event in events] != list(range(1, len(events) + 1)):
        raise RuntimeError("Journal sequence has a gap, duplicate, or out-of-order event")
    checkpoint = run_dir / "checkpoint.sqlite"
    with closing(read_only(checkpoint)) as db:
        checkpoint_seq = db.execute("SELECT MAX(journal_seq) FROM readings").fetchone()[0]
    if checkpoint_seq is None or checkpoint_seq > cutoff_seq:
        raise RuntimeError("Checkpoint has no readings or is newer than the restore point")
    recovered = run_dir / RECOVERED_DB
    backup(checkpoint, recovered)
    readings = [event for event in events if event.kind == "reading"]
    write_readings(recovered, [event for event in readings if checkpoint_seq < event.seq <= cutoff_seq])
    return checkpoint_seq, [event for event in readings if event.seq > cutoff_seq]


def write_results(run_dir, snapshots, checkpoint_seq, incident, late, elapsed):
    header = "| Phase | " + " | ".join(SENSORS) + " | Total |"
    divider = "| --- |" + " ---: |" * (len(SENSORS) + 1)
    table = [header, divider]
    for name, label, counts in snapshots:
        values = [str(counts[sensor]) for sensor in SENSORS]
        table.append(f"| [{label}]({name}.csv) | {' | '.join(values)} | {sum(counts.values())} |")

    (run_dir / "RESULTS.md").write_text(
        "# IoT telemetry recovery drill results\n\n"
        f"The simulated migration at `{incident.at_utc}` deleted {snapshots[0][2][TARGET_SENSOR]} "
        f"existing readings for `{TARGET_SENSOR}`. The timestamps belong to the synthetic scenario.\n\n"
        + "\n".join(table) + "\n\n"
        f"The SQLite checkpoint covered journal events through **{checkpoint_seq}**. "
        f"The point-in-time copy matched the state through event **{incident.seq - 1}**. "
        f"Reconciliation restored all **{len(late)}** valid readings received after the bad deployment.\n\n"
        "Row-by-row comparisons checked sensor IDs, timestamps, journal sequence numbers, and temperatures. "
        "SQLite integrity and foreign-key checks passed. The active database pointed to `recovered.sqlite` "
        "and returned the complete expected dataset. The damaged `live.sqlite` retained its pre-cutover contents.\n\n"
        f"Local restore, replay, and read verification took **{elapsed * 1000:.1f} ms**. "
        "This measures the local drill. Production recovery time would include detection, coordination, "
        "and infrastructure operations.\n",
        encoding="utf-8",
    )


def run_lab(run_dir):
    run_dir.mkdir(parents=True, exist_ok=False)
    live = run_dir / LIVE_DB
    journal = run_dir / "journal.jsonl"
    snapshots = []

    with closing(sqlite3.connect(live)) as db, db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO sensors VALUES (?)", ((sensor,) for sensor in SENSORS))
    set_active(run_dir, LIVE_DB)

    events = fixture()
    incident, = (event for event in events if event.kind == "bad_deploy")
    before, late = events[:incident.seq - 1], events[incident.seq:]
    checkpoint_size = 2 * len(SENSORS)

    def capture(name, label, path, expected):
        verify_readings(path, expected)
        snapshots.append((name, label, snapshot(run_dir, name, path)))

    first_batch = before[:checkpoint_size]
    append_events(journal, first_batch)
    write_readings(live, first_batch)
    backup(live, run_dir / "checkpoint.sqlite")

    remaining_before = before[checkpoint_size:]
    append_events(journal, remaining_before)
    write_readings(live, remaining_before)
    capture("01-before-deploy", "Before deploy", active_db(run_dir), before)

    append_events(journal, [incident])
    with closing(sqlite3.connect(live)) as db, db:
        # Faulty retention migration. Only the database created by this run is writable here.
        db.execute("DELETE FROM readings WHERE sensor_id = ?", (incident.sensor_id,))
    surviving = [event for event in before if event.sensor_id != incident.sensor_id]
    capture("02-after-bad-deploy", "After bad deploy", active_db(run_dir), surviving)

    append_events(journal, late)
    write_readings(live, late)
    capture("03-damaged-before-cutover", "Damaged DB after new readings", active_db(run_dir), surviving + late)

    start = perf_counter()
    checkpoint_seq, replay = restore(run_dir, incident.seq - 1)
    recovered = run_dir / RECOVERED_DB
    capture("04-point-in-time-restore", "Point-in-time copy", recovered, before)
    write_readings(recovered, replay)
    verify_readings(recovered, before + late)
    set_active(run_dir, RECOVERED_DB)
    capture("05-after-cutover", "After replay and cutover", active_db(run_dir), before + late)
    elapsed = perf_counter() - start
    verify_readings(live, surviving + late)
    write_results(run_dir, snapshots, checkpoint_seq, incident, late, elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "query"))
    parser.add_argument("directory", type=Path, help="New evidence directory for run, existing directory for query")
    args = parser.parse_args()
    if args.command == "query":
        for row in query(active_db(args.directory)):
            print("\t".join("" if value is None else str(value) for value in row))
        return

    try:
        run_lab(args.directory)
    except FileExistsError:
        parser.error(f"run requires a new directory: {args.directory}")
    print(f"Completed recovery drill: {args.directory / 'RESULTS.md'}")


if __name__ == "__main__":
    main()
