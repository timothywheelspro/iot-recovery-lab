# Recovering a sensor database after a bad deploy

**Local cloud-engineering lab** · Python, SQLite, SQL

## The incident

A simulated retention migration deleted all eight historical readings from one of three temperature sensors. The simulator then recorded four valid readings, bringing the damaged database to 20 readings before cutover. Recovery had to restore the deleted history and preserve those later readings.

## The recovery decision

The lab kept the damaged database available for inspection and rebuilt a separate copy from a SQLite checkpoint and a sequenced event journal. First it replayed through the last event before the migration and verified the resulting 24 readings against the pre-deploy state. Then it replayed the four valid later readings and switched the application's database pointer only after checking the candidate row by row.

## The verified outcome

The application read command returned **28 of 28 expected readings** after cutover. SQLite passed its integrity and foreign-key checks, and a fresh run reproduced all five query snapshots. The evidence includes the event journal, before-and-after query results, and the damaged and recovered database files. [Verified results](evidence/verified-run/RESULTS.md) · [Recovery runbook](RUNBOOK.md)

For a managed database, the same recovery decision applies. Restore to a known-good point, account for valid writes after that point, and validate the application against the replacement endpoint. This exercise used synthetic data and local file-backed SQLite. [Aurora DSQL recovery documentation](https://docs.aws.amazon.com/aurora-dsql/latest/userguide/point-in-time-recovery.html)
