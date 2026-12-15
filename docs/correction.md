# How much editorial work could a first pass save?

[Project overview](../README.md) · [Segmentation catalogue](../segmentations/2026-12-15/README.md) · [Download the offline calculator](workload.html)

An editor can often check a proposed outline more quickly than drawing it by hand. The useful measure is the difference in **total human time per finished page**. That includes looking for errors the software missed and undoing changes that made a line worse.

## From a review batch to the collection

The original planning example used 200 pages, three minutes per page and four contributors. That comes to ten hours of work, or two hours and thirty minutes per contributor. At two minutes per page, the same batch would take six hours and forty minutes, or one hour and forty minutes each. Each contributor would save **50 minutes**.

The December 7 planning exercise used 239,434 segmented page records. The table below applies the same calculation to the [December 15 inventory](../segmentations/2026-12-15/documents.csv). It includes 237,465 segmented pages from the main eScriptorium project and 2,166 from Anthony’s Gospel. It excludes the separate sample project and pages without lines. Those pages may still need individual assessment.

| Average human time per page | Human hours needed | Hours saved | Eight-hour days saved | Reduction |
| --- | ---: | ---: | ---: | ---: |
| 3 min · manual baseline | 11,982 | — | — | — |
| 2 min 30 s | 9,985 | 1,997 | 250 | 16.7% |
| 2 min | 7,988 | 3,994 | 499 | 33.3% |
| 1 min 30 s | 5,991 | 5,991 | 749 | 50.0% |

Multiply the page count by the difference in minutes per page and divide by 60 to obtain hours saved. Divide the unrounded hours by eight to obtain working days. Figures are rounded independently. The scenarios exclude machine runtime, setup and coordination. If only some pages benefit, apply the saving to those pages alone and include any extra checking time on the others.

![Comparison of four human workload scenarios](editorial-time.svg)

## What the pilot showed

The December 2026 pilot examined **180 pages** from Sinai Arabic 291 (100), 286 (60) and 418 (20). The selection included 100 pages preselected for flags, 60 random pages and 20 corrected controls. The screen flagged 135 pages overall, including 31 of the 60 random pages. Because the pilot deliberately included difficult cases, its overall flag rate cannot be extrapolated to all manuscripts.

In the 8 December review log, editors had marked **30 pages** as reviewed. They recorded 136 decisions. A page may contain several findings.

| Finding | Confirmed | Adjustment requested | Cleanup accepted |
| --- | ---: | ---: | ---: |
| Possible line fragments | 80 | 24 | — |
| Overlapping outlines | 23 | 6 | — |
| Repeated polygon vertices | — | — | 3 |
| **Total** | **103** | **30** | **3** |

Confirming a flag means that the reviewer agreed with the diagnosis. Only the repeated-vertex proposals supplied replacement geometry in this pilot. Reviewers marked missed issues on five pages. On some openings, marks that looked like pieces of a line came from the facing page. The editor needs the image to decide which marks to retain.

The [Sinai Arabic 418 package](../segmentations/2026-12-15/collection/doc-0407.zip) illustrates a separate way to avoid redrawing lines. The project reused existing geometry for 346 pages containing 7,229 lines. A comparison after import found all 346 pages and all 7,229 lines unchanged. This check established that the geometry survived the transfer. No time saving was measured.

## How we will test the estimates

For a timing comparison, select pages across hands, layouts and image quality. Balance the two workflows across editors and avoid having anyone correct the same page twice. Time correction from the first inspection through final approval. Record missed lines, misplaced dots, harmful edits and reading-order errors in both groups. Compare times at equivalent editorial quality.

After manual segmentation correction, assess AGAPET on held-out, manually transcribed passages. Report character accuracy as **100% minus character error rate**. The forecast of 88–95% character accuracy corresponds to a character error rate of 5–12%. Insertions, deletions and substitutions count against the reference character total. Document the treatment of diacritics and spelling variants, and report variation by manuscript alongside the collection-wide estimate. Word accuracy requires separate evaluation.

[Aggregate pilot figures](pilot.csv) · [Collection inventory](../segmentations/2026-12-15/documents.csv)
