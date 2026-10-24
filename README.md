# Sinai Arabic HTR — AGAPET correction experiments

Pipeline for manuscript PAGE XML extraction, image pairing, original segmentation overlay, and **reversible** automated correction proposals for the updated AGAPET model (trained on Christian Arabic handwriting across the 9th–19th centuries).

**Status (2026-10-24):** 77 eScriptorium export ZIPs found; 76 sampled XML records; deduplicated to 44 distinct document/page records; 44/44 corresponding image files passed the image-dimension check and original overlay rendering. Actual eScriptorium page order and image identity remain to be verified. Files and model weights remain local.

## Versioned scripts
- `scripts/extract_escriptorium_first_pages.sh`: inspect locally exported PAGE XML ZIPs and extract apparent first pages (natural filename order, **not** Django document order).
- `scripts/resolve_sinai_first_pages.py`: deduplicate by document/page, use only supported image evidence, preserve export history.
- `scripts/render_sinai_overlays.py`: render red original PAGE XML contours on source images and HTML index.
- `src/segmentation/sinai_dot_recovery.py`: experimental image-aware ink-component / polygon correction **v2**, using localized component-to-polygon bridges rather than convex hulls. Keeps original polygon coverage and checks neighboring line exclusions. **Do not import proposed XML into eScriptorium until visually reviewed.**

Localized contour-extension v2 is now version-controlled. Synthetic-page execution succeeded; regression tests are in `tests/test_dot_recovery.py` and should be run locally. Real manuscript results remain unverified.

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

## Conservative pilot (v2; **diagnostic only**)
```bash
python src/segmentation/sinai_dot_recovery.py \
  data/verified_first_pages/selected_manifest.csv \
  data/dot_recovery_pilot --documents 44 42 35
```
Document 44 = Sinai 291, document 42 = Sinai 289, document 35 = Sinai 282. Pilot v1 processed three pages without runtime failures, but rejected 10, 15 and 13 line candidates respectively, and proposed 0, 1 and 1 lines. These figures are v1 only. Rerun v2 on the same pages.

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
