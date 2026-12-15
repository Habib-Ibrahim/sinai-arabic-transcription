# Sinai Arabic segmentation catalogue

Snapshot of 15 December 2026 · [Document inventory](documents.csv) · [Comparison with the first batch](comparison.csv) · [Checksums and package details](packages.json)

Upload in progress. **121 of 640** document packages are available. Links identify the verified files included in this commit. Counts below cover the entire inventory.

## Find a manuscript

[Arabic 1–199](arabic-001-199.md) · [200–399](arabic-200-399.md) · [400–599](arabic-400-599.md) · [600 onwards](arabic-600-plus.md) · [New Finds](new-finds.md) · [Samples](samples.md)

| eScriptorium project | Documents | Page records | With lines | Lines |
| --- | ---: | ---: | ---: | ---: |
| Sinai All Manuscripts HTR | 594 | 247,257 | 237,465 | 4,994,110 |
| Anthony’s Gospel | 3 | 2,202 | 2,166 | 41,077 |
| **Principal records** | **597** | **249,459** | **239,631** | **5,035,187** |
| Sinai (separate samples) | 43 | 119 | 117 | 1,923 |

The principal records have lines on 96.06% of their pages. The 43 sample documents overlap with the larger collection, so their totals are reported separately. Document 19 is a training set without a confirmed shelfmark and is excluded. Each document is read in its own read-only database transaction.

## How to use a package

1. Download a ZIP from a shelfmark list. The four-digit number in its filename is the eScriptorium document ID.
2. Open **pages.csv** inside the ZIP. Each row gives the source image name, page order, database part ID, dimensions when geometry is present, and a relative XML path. The path uses the part ID so that duplicated image names cannot overwrite one another.
3. Pair the XML with your local image using the recorded filename and dimensions. Each XML file contains PAGE 2019 geometry. Line and region IDs derive from database keys. Images and transcription text are excluded.

The files preserve the original coordinate sequence of each available polygon and baseline. Region contours or line masks absent from eScriptorium remain absent. Lines with no assigned region are grouped under **unassigned**. Within each region, lines follow database order. No new reading order across regions is inferred. The export excludes editorial layers, label taxonomies and revision history. Strict PAGE consumers may require explicit region polygons.

## Pages with no lines

The principal records contain 9,828 pages without lines. Of these, 4,634 belong to the ten documents below. A page with neither regions nor lines has only an index entry. Some omissions may be deliberate, including duplicate images.

| Sinai Arabic | Document | Pages with lines | Source pages | Lines |
| --- | ---: | ---: | ---: | ---: |
| [105](collection/doc-0070.zip) | 70 | 0 | 504 | 0 |
| [114](collection/doc-0076.zip) | 76 | 0 | 977 | 0 |
| [161](collection/doc-0120.zip) | 120 | 0 | 563 | 0 |
| 229 (pending) | 175 | 0 | 295 | 0 |
| 368 (pending) | 361 | 0 | 511 | 0 |
| 370 (pending) | 362 | 0 | 411 | 0 |
| 373 (pending) | 364 | 0 | 477 | 0 |
| 374 (pending) | 365 | 0 | 276 | 0 |
| NF X 61 (pending) | 644 | 0 | 316 | 0 |
| NF X 62 (pending) | 645 | 0 | 304 | 0 |

## Changes since the first batch

[The original ZIPs](../README.md) remain available for comparison. The cross-check matches source document and image stem, checks dimensions, then compares the unordered collection of paired line polygons and baselines, preserving duplicate counts. It ignores XML IDs, line order and region changes. All 2,109 earlier XML records matched by filename and dimensions, including three alternate sample records for Arabic 291. Of these, 49 have different line geometry. Arabic 76 gained 475 pages with lines and NF X 67 gained two.

## Verification

The package list includes a SHA-256 digest or Git blob ID for each linked ZIP. Each archive has been checked against the page index and live inventory before upload. Technical checks do not establish scholarly review or the accuracy of segmentation against the images.

See [the export instructions](../../scripts/SINAI.md) for reproduction and resuming an interrupted job.
