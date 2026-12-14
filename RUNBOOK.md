# IoT telemetry recovery runbook

## Scope and success criteria

Use this procedure with the synthetic lab. A faulty retention migration removed one sensor's history while ingest continued. Recovery is complete when the pre-deploy state matches all 24 original readings, all four later valid readings have been reconciled, and the active query returns 28 readings from the recovered database. The checks compare individual readings as well as counts.

## Rehearse the incident

From the project folder, create a new run. The script executes the stages below and saves a separate CSV at each stage.

```sh
python3 recovery_lab.py run evidence/rehearsal-01
```

1. **Confirm the impact.** Compare `01-before-deploy.csv` with `02-after-bad-deploy.csv`. The fleet total drops from 24 to 16, and `cold-room-02` drops from eight to zero. Check `03-damaged-before-cutover.csv` to see the four subsequent readings and the damaged total of 20.
2. **Preserve the source and set the restore boundary.** Keep `live.sqlite` and `journal.jsonl` for inspection. The bad deployment is journal event 25 at `2026-12-14T14:08:00Z` in the synthetic timeline. Use event 24 as the last known-good event. Check that the SQLite checkpoint ends at event 6 and the journal sequence has no gaps before replay.
3. **Restore a separate database.** Copy `checkpoint.sqlite` to `recovered.sqlite` and replay telemetry events 7–24. Check `04-point-in-time-restore.csv` against the pre-deploy snapshot. Each sensor should have eight readings, with the same timestamp bounds. The script also compares each row's ID, timestamp, journal sequence, and temperature against the expected data.
4. **Reconcile new readings.** Replay valid telemetry events 26–29 from the journal while leaving event 25 out of the recovery. The result should contain 9 readings for `cold-room-01`, 10 for `cold-room-02`, and 9 for `loading-dock-01`. The table's primary key prevents duplicate sensor and timestamp pairs. Confirm that `PRAGMA integrity_check` reports `ok` and `PRAGMA foreign_key_check` returns zero rows.
5. **Switch and verify.** After validation, update `active-db.txt` to select `recovered.sqlite`. Verify through the application's read command below. Capture `05-after-cutover.csv` and keep `RESULTS.md` with the other evidence. The original database should still have 20 rows, which preserves the state immediately before cutover.

```sh
python3 recovery_lab.py query evidence/rehearsal-01
```

## If validation fails

- If the journal is incomplete, the restore boundary is uncertain, or the candidate differs from the expected data, hold cutover. Preserve the failed run and investigate the checkpoint, journal, and snapshot CSVs. Use a fresh directory for a new rehearsal.
- If the active read fails after cutover, inspect `active-db.txt` and query `recovered.sqlite` directly in read-only mode. Keep the damaged database as evidence. Resume serving only after the selected database passes the expected-data and read-path checks.

## Record the outcome

Keep the incident sequence, snapshot comparison, records recovered, records still missing, and elapsed time through read verification. This fixture has four valid post-deploy readings to reconcile and expects zero missing readings after recovery. The reported timing covers the local restore through read verification. A production exercise would also time detection and coordination, and would need a plan for writes in flight at cutover.
