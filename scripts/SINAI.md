# Live eScriptorium export

The scripts read the two named Sinai projects plus documents 45, 46 and 47 in Anthony’s Gospel. They are specific to this installation. The project slugs and the Gospel document IDs are defined in [sinai_inventory.py](sinai_inventory.py). Check them before using another database.

## From Ubuntu

Use the project’s existing eScriptorium environment with PostgreSQL and Python 3.11 or later. Run from the repository root. Choose a new output directory for each snapshot.

```bash
export SINAI_OUT="$HOME/sinai-snapshots/$(date +%F)"
bash scripts/sinai-live.sh inventory
bash scripts/sinai-live.sh full
python3 scripts/verify_snapshot.py "$SINAI_OUT/full"
```

The launcher expects `~/escriptorium-local/scripts/common.sh`. Set `ESCRIPTORIUM_ROOT` to change this path. The default destination is a folder called `sinai-live` beside the checkout. The command `bash scripts/sinai-live.sh pilot` runs the overlap sample and Arabic 100 in a separate folder. Only the local output files are written. No files are pushed to GitHub by these commands.

## Resume or refresh

Repeat the full command with the same destination to resume. Completed archives are reused only when the stored source summary and archive digest match. A match does not detect coordinate edits that leave the counts unchanged. For a fresh export after edits, choose another directory. Check a failed document before removing any partial files. ZIPs with a .part suffix are incomplete.

Each package contains a page inventory and geometry XML. The export checks page, line and segmented-page totals against the initial database query. The verification script checks the archive checksums, page IDs, XML hashes, allowed element names and counts. Use `--partial` during export to inspect documents with completed JSON records. Use `--quick` for hashes and indexes only.

The verification command for the finished GitHub snapshot is `python3 scripts/verify_snapshot.py segmentations/2026-12-15` once the complete.json manifest is present. The private database, original images and transcription layers are unnecessary for verification.
