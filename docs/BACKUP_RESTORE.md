# Backup and restore

1. `uv run egxlab backup [--dest D:\EGXBackups]` uses the SQLite online-backup API to take a coherent snapshot. It does
   not copy a live WAL file. Reports and the registry are copied too. Every file is hashed into `manifest.json`, and
   `PRAGMA integrity_check` is recorded. The ledger chain head is appended to `<home>/checkpoints.jsonl`.
2. **Independent destination.** A second folder on the same disk is not a backup. Either point `--dest` at an external or
   cloud-synced drive that you control, or configure restic for encrypted copies: install restic, then set
   `RESTIC_REPOSITORY` and `RESTIC_PASSWORD_FILE`. With those set, `backup` and `scheduled` run `restic backup` on the
   snapshot. Without them, the output says `not configured`.
3. Keep a copy of `checkpoints.jsonl` off the PC, for example by emailing it to yourself weekly. The hash chain is
   tamper-evident only relative to checkpoints kept elsewhere. It is not proof against someone with administrator
   access to this PC.
4. **Restore** goes into an empty folder only: `uv run egxlab restore <backup_dir> <empty_dir>`. The manifest hashes and
   SQLite integrity are verified first. Then check the restore:
   `uv run egxlab --home <empty_dir> --mode real verify --report-id <id> --json <empty_dir>\reports\real\<date>\<id>.json`
   rebuilds the ledger chain check and reproduces the saved report's numbers.
5. Tested: `tests/invariants/test_pipeline_daily.py::test_restore_to_clean_directory_reproduces_saved_report`.
   It restores to a clean directory, reproduces the saved report, rebuilds an identical ledger, verifies the chain and
   checkpoints, and refuses to restore into a non-empty folder.
