# Sinai Arabic manuscript segmentations

First batch · 15 December 2026 · PAGE XML 2019-07-15

Each ZIP contains one XML file per page with at least one text line. The table counts the principal export for each shelfmark. **Source pages** counts the records in those exports. For some manuscripts the export covers only a few selected folios.

| Shelfmark and download | Source pages | Segmented pages | Lines |
| --- | ---: | ---: | ---: |
| [Sinai Arabic 11](sinai-ar-011.zip) | 2 | 2 | 36 |
| [Sinai Arabic 76](sinai-ar-076.zip) | 160 | 160 | 2,176 |
| [Sinai Arabic 202](sinai-ar-202.zip) | 3 | 3 | 101 |
| [Sinai Arabic 205](sinai-ar-205.zip) | 3 | 3 | 135 |
| [Sinai Arabic 208](sinai-ar-208.zip) | 3 | 1 | 17 |
| [Sinai Arabic 286](sinai-ar-286.zip) | 722 | 718 | 14,731 |
| [Sinai Arabic 291](sinai-ar-291.zip) | 825 | 813 | 15,237 |
| [Sinai Arabic 418](sinai-ar-418.zip) | 510 | 346 | 7,229 |
| [Sinai Arabic NF X 67](sinai-ar-nf-x-67.zip) | 66 | 60 | 1,161 |
| **Total** | **2,294** | **2,106** | **40,823** |

## Reading the data

Use the shelfmark together with the image filename to identify a page. Extract each ZIP into its own folder because filenames such as `4v.xml` recur across manuscripts. The XML retains the original image name and dimensions, region and line IDs, coordinate sequences, baselines, structural labels and source metadata. The conversion removes all `TextEquiv` elements. The ZIPs exclude images, recognition results and model weights.

The [separate sample for Sinai Arabic 291](sinai-ar-291-sample.zip) preserves document 44, folios 78v, 79r and 79v. These same folios occur in document 45. On 79r, the sample records 19 lines and the principal export records 20. The sample's 53 lines are excluded from the totals above. When aggregating the CSV files, exclude the package named `sinai-ar-291-sample` to reproduce the table.

The [page index](pages.csv) records every source page, including 188 with no lines in the principal exports. An empty output checksum means the page was omitted from its ZIP. A zero line count alone cannot distinguish blank pages, skipped duplicates and pages awaiting segmentation. The [inventory](inventory.csv) lists sources, counts and SHA-256 digests for all ten packages.

## Geometry and review

All 40,823 lines in the principal exports have both a polygon and a baseline. The converter checks that their coordinate strings remain unchanged. These checks do not establish reading order, mask accuracy, complete capture of diacritics or manual review.

- In Arabic 76, 286, 291 and NF X 67, eScriptorium groups lines in regions without region polygons. The line geometry is present. Strict PAGE consumers may require explicit region outlines.
- In Arabic 418, fol. 21r, three corners of a full-page region use the image width or height as an edge coordinate. The strict pixel-index check flags these under `outside_vertices`. The original coordinates are preserved. No line vertices triggered this check.

## Verification and rebuilding

From the repository root, run the following command using Python 3.10 or later. It checks ZIP digests, membership, individual XML hashes, allowed elements, geometry counts and inventory totals without accessing the source exports.

```sh
python3 scripts/segmentations.py
```

To rebuild, use a working copy and place the original exports listed in [sources.csv](sources.csv) in a single directory. The entry for Arabic 76 is an extracted folder. The following command rewrites the ZIPs and CSV inventories in that working copy. Compression library versions may affect ZIP checksums.

```sh
python3 scripts/segmentations.py --build /path/to/exports
```
