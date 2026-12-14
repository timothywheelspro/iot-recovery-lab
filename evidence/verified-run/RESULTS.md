# IoT telemetry recovery drill results

The simulated migration at `2026-12-14T14:08:00Z` deleted 8 existing readings for `cold-room-02`. The timestamps belong to the synthetic scenario.

| Phase | cold-room-01 | cold-room-02 | loading-dock-01 | Total |
| --- | ---: | ---: | ---: | ---: |
| [Before deploy](01-before-deploy.csv) | 8 | 8 | 8 | 24 |
| [After bad deploy](02-after-bad-deploy.csv) | 8 | 0 | 8 | 16 |
| [Damaged DB after new readings](03-damaged-before-cutover.csv) | 9 | 2 | 9 | 20 |
| [Point-in-time copy](04-point-in-time-restore.csv) | 8 | 8 | 8 | 24 |
| [After replay and cutover](05-after-cutover.csv) | 9 | 10 | 9 | 28 |

The SQLite checkpoint covered journal events through **6**. The point-in-time copy matched the state through event **24**. Reconciliation restored all **4** valid readings received after the bad deployment.

Row-by-row comparisons checked sensor IDs, timestamps, journal sequence numbers, and temperatures. SQLite integrity and foreign-key checks passed. The active database pointed to `recovered.sqlite` and returned the complete expected dataset. The damaged `live.sqlite` retained its pre-cutover contents.

Local restore, replay, and read verification took **3.0 ms**. This measures the local drill. Production recovery time would include detection, coordination, and infrastructure operations.
