# IoT telemetry recovery lab

Recover a sensor application from a faulty database migration using Python, SQLite, and synthetic data. The lab starts with 24 temperature readings from three sensors. A faulty retention migration deletes the eight historical readings for one sensor, and four valid readings arrive before recovery. The drill rebuilds a separate database and verifies that the application's read command returns all 28 expected readings after cutover.

## Run locally

Use Python 3.9 or newer with the standard `sqlite3` module. Run both commands from this project folder.

```sh
python3 recovery_lab.py run evidence/rehearsal-01
python3 recovery_lab.py query evidence/rehearsal-01
```

Choose a fresh directory for each run. The script refuses to reuse an existing directory, so earlier evidence stays available. The lab uses local files and the Python standard library. It requires zero AWS resources, credentials, or spend.

## Recovery design

![The scenario runner writes to a live SQLite database and an event journal. A checkpoint and journal replay rebuild a separate database. The read command switches to it after all 28 readings pass validation.](architecture.png)

<details>
<summary>Mermaid diagram</summary>

```mermaid
flowchart TD
    RUNNER["Scenario runner and synthetic sensors"] -->|Append events| JOURNAL["Event journal (journal.jsonl)"]
    RUNNER -->|Ingest readings and apply faulty migration| LIVE[("Live SQLite database")]
    LIVE -->|Back up before deploy| CHECKPOINT[("SQLite checkpoint")]
    CHECKPOINT -->|Copy checkpoint| RESTORED[("Recovered SQLite database")]
    JOURNAL -->|Replay through event 24, then reconcile four later readings| RESTORED
    CLI["Application read command"] --> POINTER["Database selector (active-db.txt)"]
    POINTER -->|Before cutover| LIVE
    POINTER -->|After validation and cutover| RESTORED
```

</details>

1. **Checkpoint and journal.** Save a SQLite backup after the first six readings. Record scenario events in sequence in a separate JSON Lines journal so valid arrivals remain available for replay.
2. **Incident.** Apply a faulty migration to the lab's live copy. Save a query immediately after the delete and another after the four later readings arrive.
3. **Point-in-time restore.** Copy the checkpoint and replay readings through journal event 24, immediately before migration event 25. Compare the reconstructed rows with the pre-deploy data.
4. **Reconciliation and cutover.** Import the four later readings, check the exact expected dataset, and switch the application's local database pointer. Run the read command against the selected database and retain the damaged copy for inspection.

This models application recovery with a SQLite snapshot and a simulator-owned event journal. Journal sequence is the ordering key in this exercise. The deployment and writes run in a single process, and the drill assumes a complete journal and paused writes during the final cutover. On Aurora DSQL, AWS manages the point-in-time history and restores into a new cluster with a new endpoint. The application team still has to validate the data, reconcile later valid writes where possible, and switch the application connection. [Aurora DSQL point-in-time recovery](https://docs.aws.amazon.com/aurora-dsql/latest/userguide/point-in-time-recovery.html)

## Evidence

- [Portfolio case study](CASE-STUDY.md)
- [Recovery runbook](RUNBOOK.md)
- [Verified run and five query snapshots](evidence/verified-run/RESULTS.md)
- [Query used for every snapshot](queries.sql)
- [Recovery simulator](recovery_lab.py)

The repository tracks the verified run, including the checkpoint, damaged database, recovered database, and synthetic event journal. New runs under `evidence/` stay local. An independent check using the SQLite CLI is optional.

```sh
sqlite3 -readonly -header -column evidence/verified-run/recovered.sqlite < queries.sql
```
