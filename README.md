# Sinai Arabic Transcription

The project aims to transcribe the Arabic manuscripts of Saint Catherine’s Monastery, Sinai. Before a recognition model can read a line, it needs to know which marks belong to it. A boundary drawn just above the body of an Arabic letter can leave out the dots that distinguish **ب، ت، ث**. A boundary drawn too widely can bring in ink from the next line.

[Browse the manuscript catalogue](segmentations/2026-12-15/README.md) · [Download the inventory](segmentations/2026-12-15/documents.csv) · [Check the files](scripts/SINAI.md)

## Why correct segmentation automatically first?

Across **239,631 segmented pages**, saving just **one minute per page** would free approximately **3,994 hours**, or **499 eight-hour working days**, for other editorial work.

The project’s planning example allows three minutes per page for manual correction. At that pace, the principal collection would take about **11,982 hours**. If an automated first pass brought the remaining work down to two minutes per page, including inspection and repairs, editors would need about **7,988 hours**. That is a **one-third reduction in human effort**.

![Projected editorial hours with three minutes of manual work per page compared with 2.5, 2 and 1.5 minutes after automated correction.](docs/editorial-time.svg)

These are planning estimates. The project has yet to measure the time saved in a controlled comparison. The [calculation and pilot results](docs/correction.md) explain the assumptions and how to test them.

## From page image to transcription

1. **Automated first pass.** Check the polygons that enclose each line and the baselines that follow the writing. Propose repairs for clipped marks and flag possible fragments, overlaps and irregular layouts. Keep the original geometry for comparison.
2. **Manual correction comes next.** Editors will compare the proposed boundaries with the manuscript images, restore missing marks, resolve split or merged lines, distinguish marginalia from the main text and check reading order. They will also inspect pages where the automated checks found no problem.
3. **Handwritten text recognition.** Once editors have corrected the segmentation, the project will run AGAPET recognition with Kraken. The expected **collection-wide character accuracy is 88–95%**. This is a forecast. The project will evaluate it against independently transcribed samples covering different manuscripts, hands and layouts.

## What is available

The **15 December 2026** snapshot contains **640 document packages**. The principal collection comprises 597 document records. Another 43 packages preserve selected samples, some of which repeat folios in the principal collection. The workload estimate excludes those samples.

![Coverage across 597 principal document records. Of 249,459 page records, 239,631 contain at least one line and 9,828 have no lines.](docs/coverage.svg)

Coverage counts pages with at least one recorded line. It cannot tell us whether every line and dot was captured correctly. Some pages have deliberately been left without segmentation to avoid duplication.

| Browse by shelfmark | Document packages |
| --- | ---: |
| [Arabic 1–199](segmentations/2026-12-15/arabic-001-199.md) | 170 |
| [Arabic 200–399](segmentations/2026-12-15/arabic-200-399.md) | 169 |
| [Arabic 400–599](segmentations/2026-12-15/arabic-400-599.md) | 154 |
| [Arabic 600 onwards](segmentations/2026-12-15/arabic-600-plus.md) | 41 |
| [New Finds](segmentations/2026-12-15/new-finds.md) | 63 |
| [Separate samples](segmentations/2026-12-15/samples.md) | 43 |

Each ZIP contains a page index and PAGE XML geometry. **Manuscript images and transcription text are excluded.** To try a small example, download the [Sinai Arabic 11 sample](segmentations/2026-12-15/samples/doc-0002.zip), open `pages.csv` and pair the XML with a local copy of the named image at the recorded dimensions.

[Snapshot and checksums](segmentations/2026-12-15/complete.json) · [Earlier nine-shelfmark batch](segmentations/README.md) · [Comparison of the two exports](segmentations/2026-12-15/comparison.csv)

Project lead · Habib Ibrahim
