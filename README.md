# Sinai Arabic HTR — AGAPET correction experiments

Pipeline for manuscript PAGE XML extraction, image pairing, original segmentation overlay, and **reversible** automated correction proposals for the updated AGAPET model (trained on Christian Arabic handwriting across the 9th–19th centuries).

**Status (2026-10-24):** 77 eScriptorium export ZIPs found; 76 sampled XML records; deduplicated to 44 distinct document/page records; 44/44 corresponding image files passed the image-dimension check and original overlay rendering. Actual eScriptorium page order and image identity remain to be verified. Files and model weights remain local.

## Versioned scripts
- `scripts/extract_escriptorium_first_pages.sh`: inspect locally exported PAGE XML ZIPs and extract apparent first pages (natural filename order, **not** Django document order).
- `scripts/resolve_sinai_first_pages.py`: deduplicate by document/page, use only supported image evidence, preserve export history.
- `scripts/render_sinai_overlays.py`: render red original PAGE XML contours on source images and HTML index.
- `src/segmentation/sinai_dot_recovery.py`: experimental image-aware polygon correction **v3**. It tests lossless raster-to-polygon reconstruction with minimal outward padding, while retaining strict other-line overlap, original-area coverage, and area-growth safeguards. Do not import proposals before visual review.ng localized component-to-polygon bridges rather than convex hulls. Keeps original polygon coverage and checks neighboring line exclusions. **Do not import proposed XML into eScriptorium until visually reviewed.**

Localized extension v3 is in the version-controlled module. It addresses the pilot v2 finding that all 40 candidate lines failed final contour validation due to lost original mask pixels. Actual acceptance and recognition improvement have not yet been tested.n-controlled. Synthetic-page execution succeeded; regression tests are in `tests/test_dot_recovery.py` and should be run locally. Real manuscript results remain unverified.

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Process existing eScriptorium exports
```bash
bash scripts/extract_escriptorium_first_pages.sh \
  ~/escriptorium-local/data/media data/first_pages
python scripts/resolve_sinai_first_pages.py \
  data/first_pages/manifest.csv ~/escriptorium-local/data/media \
  data/verified_first_pages
python scripts/render_sinai_overlays.py \
  data/verified_first_pages/selected_manifest.csv data/segmentation_overlays
```

## Conservative pilot (v3; **diagnostic only**)
```bash
python src/segmentation/sinai_dot_recovery.py \
  data/verified_first_pages/selected_manifest.csv \
  data/dot_recovery_pilot_v3 --documents 44 42 35
```
Document 44 = Sinai 291, document 42 = Sinai 289, document 35 = Sinai 282. Pilot v1 processed three pages without runtime failures, but rejected 10, 15 and 13 line candidates respectively, and proposed 0, 1 and 1 lines. These figures are v1 only. Rerun v3 on the same pages, using a separate output directory.

## Required next steps
1. Validate XML/image identity and actual first-page ordering against the local Django document records.
2. Validate localized contour extension against manuscript images, with attention to marginalia, split lines and preservation of original masks.
3. Separate neighbor-overlap, area-budget and contour-reconstruction rejection reasons.
4. Visually inspect all candidate changes against original page images, including displaced dots, marginalia and bleed-through.
5. Rerun the **same updated AGAPET model** on original and changed polygons, maintaining model/hash/version and decoding parameters.
6. Evaluate conventional CER, dot-insensitive CER, WER, exact-word accuracy and deterioration rates against **held-out** manually corrected reference transcriptions.

Retain original PAGE XML, image identifiers, source ZIP, export history, correction provenance, and acceptance/rejection decisions. Do not automatically normalize historical spelling or claim better recognition without measured improvement.

## Regression tests
```bash
PYTHONPATH=. python -m unittest discover -s tests -v
```

### V3 diagnostics
The pilot v2 returned 0/40 proposed lines because `final_contour_safeguard` consistently detected original-area loss. V3 attempts raster contours with 0–3 pixels outward padding, and accepts a proposal only when it preserves the original polygon mask exactly, does not overlap another line's exclusion region, and remains within the existing area-growth budget. Rejections record `contour_attempts` with the separate metrics. **Extra padding is not automatic acceptance.**

### Real-data pilot v3 result (reported 2026-10-24)
On Sinai documents 35 (282), 42 (289), and 44 (291), v3 returned **14/14, 16/16, and 10/10** candidate lines respectively, with **zero rejected lines**. V1 returned 1/14, 1/16, 0/10; v2 returned 0/14, 0/16, 0/10. This is a change in proposal acceptance, **not evidence of improved or safe segmentation**. Before using these XML files, inspect area growth, contour padding, excluded neighbor ink, visual geometry, and downstream fixed-AGAPET recognition changes. The full real-data files and proposal report remain local.

### Ink-coverage audit (v3 proposals)
Run `python scripts/audit_dot_recovery.py data/dot_recovery_pilot_v3/proposals.json` after the pilot. This writes `ink_coverage_audit.csv` with added polygon pixels, Otsu-thresholded dark pixels, lost original pixels and component counts for each proposed line. Dark-pixel ratios are diagnostics **not** proof of dot ownership or safe geometry. On the three-page pilot, v3 proposed changes to 40 lines, with 5,608 total added polygon pixels (docs 35: 2,095; 42: 2,487; 44: 1,026), zero contour padding. Visual checking and same-model AGAPET recognition remain required.

## Offline line-review workflow (experimental)

Generate an HTML gallery for all proposed lines, with enlarged original/candidate regions and red highlights of newly included polygon pixels:

```bash
python scripts/build_line_review.py data/dot_recovery_pilot_v3/proposals.json data/dot_recovery_pilot_v3/line_review.html
xdg-open data/dot_recovery_pilot_v3/line_review.html
```

The browser viewer embeds crops, permits accept/reject and a reason for every line, and downloads `sinai_review_decisions.json`. Selections are NOT autosaved: download the decision file before closing/reloading the browser. Do not accept merely because the expanded area looks dark; verify line ownership.

After reviewing, export ONLY manually accepted polygons (reason `correct_recovery`) to a new output directory:

```bash
python scripts/export_reviewed_pagexml.py \
  data/dot_recovery_pilot_v3/proposals.json \
  ~/Downloads/sinai_review_decisions.json \
  data/reviewed_pilot_v3
```

The exporter validates original XML hashes, checks line IDs, and copies original XML with only explicitly accepted polygon coordinates replaced. It never overwrites source XML or an existing reviewed XML output. If no lines were accepted, output XML is identical in geometry to the original. It does not apply transcription correction. These scripts require local execution and validation before being treated as production ready. Dot ownership still requires scholarly review; no reliable automatic dot-ownership classifier has been established.

### Diagnose omitted dots before adjusting the correction radius
For the example Sinai 289, fol. 172r, line `eSc_line_56f1bd98`, run:

```bash
python scripts/diagnose_line_dots.py \\
  data/verified_first_pages/selected_manifest.csv 42 eSc_line_56f1bd98 \\
  data/dot_diagnostics --reach 32
```

Inspect the generated numbered PNG and JSON. The diagnostic identifies dark connected components near the original polygon and reports size, how much is outside, distance, horizontal position and neighbor exclusion. This is **diagnostics only**: it does not modify PAGE XML or assert dot ownership. Some dots can be connected to larger strokes and are therefore not separate components. Do not increase the main algorithm's allowed radius until missing candidates are reviewed against adjacent lines and manuscript-specific dotting.

## Collection-scale paired evaluation: 30 pages per manuscript

For every Sinai manuscript, sample approximately 30 pages with **both** the original eScriptorium PAGE XML segmentation and a **manually verified/corrected** PAGE XML counterpart. These must describe the *same page image and resolution*. A v3 machine-generated proposal is **not ground truth**.

Choose pages across the manuscript (beginning, middle, end), covering changes in writing density, damage, marginalia, tables/headings and different layouts; use a fixed seed for reproducibility. If a document has fewer than 30 usable pages, retain all and record the total. Keep a held-out subset of manuscripts/scribes for subsequent evaluation rather than optimizing on every pair.

Preferred local directory layout:

```text
data/paired_30/
  raw/sinai_291/78v.xml
  corrected/sinai_291/78v.xml
  images/sinai_291/78v.jpg
  manifest.csv
```

The manifest should record manuscript shelfmark, eScriptorium document ID, page ID/order, image filename/hash, raw XML hash, corrected XML hash, copyist/date where known, correction source, reviewer, and sampling stratum. Store original exports untouched.

Compare geometry without overwriting source files:

```bash
python scripts/compare_pagexml_pairs.py \
  data/paired_30/raw data/paired_30/corrected data/paired_30/comparison
```

Outputs: `line_comparisons.csv`, `issues.json`, `summary.json`. Comparison reports original/corrected area, added/removed pixels, IoU and bounding boxes for *stable matched line IDs*. It **does not** yet detect specific error classes or automatically align split/merged/renamed lines. These need a follow-up image-aware matcher and explicit labels, especially for marginalia, cut letters, displaced dots, missed lines, and fragmented polygons.

Do not train or calibrate segmentation repair on test manuscripts, and do not assume every change made by a reviewer is correct without quality control.

### CRITICAL: historical export backup is not a project snapshot
The `scripts/backup_existing_sinai_exports.sh` script only copies previously exported ZIP files matching a filename pattern. A local run found 78 ZIPs and 1,694 PAGE XML entries, whereas the active eScriptorium project `sinai-all-manuscripts-htr` is expected to contain approximately 250,000 pages. **Do not use this script as a current-state project backup.** A true backup must target the project by Django ID, use its native export paths, and preserve originals and a database snapshot. Verify total document and page counts before any export. Do not run a full 250k-page Django job until the export implementation and disk capacity are checked.

### Verified active eScriptorium scope (2026-10-25)
The Django application database (queried with the environment of the running server) reports Project **ID 6**, `Sinai All Manuscripts HTR`, **594 documents, 247,257 DocumentPart pages**. Other projects must not be included: ID 5 Anthony's Gospel (2,202 pages), ID 2 Sinai (119 pages), ID 4 Segmentation (32 pages). Never equate historical ZIP export counts with Project 6's current PAGE XML. Export using native `apps/imports/export.py` `PageXMLExporter` and verify all pages before declaring the backup complete.

### Experimental validation-informed correction calibration

Run `scripts/calibrate_validation_geometry.py` on the matched validation
PAGE XML and Project 6 archive. It learns the distribution of **relative
bounding-box offsets** between raw and validation line pairs, using a
deterministic **manuscript-level holdout**. It **does not rewrite PAGE XML**
and does not claim the validation polygons are error-free. Exclude low-IoU
candidate pairs (likely split/merged lines) and very large offsets.

```bash
~/escriptorium-local/runtime/escriptorium-venv/bin/python \
  scripts/calibrate_validation_geometry.py \
  "/mnt/c/Users/Benutzer FB06/Downloads/Validation data (2).zip" \
  ~/sinai-htr-backups/project6-raw \
  data/validation_vs_raw_v2/identity_matches.csv \
  data/validation_polygon_comparison/line_pairs.csv \
  data/validation_geometry_calibration
```

Inspect `calibration.json` and `line_offsets.csv` before developing
image-constrained polygon proposals. Uniformly shifting/extending every bbox
would be unsafe: local ink evidence, neighbor exclusions, exact preservation
of existing polygons, and review gates remain mandatory. The current
`sinai_dot_recovery.py` stays the existing experimental proposal generator;
this calibration is a separate stage, not a production correction model.
