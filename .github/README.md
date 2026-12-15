# Sinai Arabic Transcription

The project aims to transcribe the Arabic manuscripts of Saint Catherine’s Monastery, Sinai. The first stage documents where the lines of text appear on each page so that readers can inspect the layout and align future transcriptions with manuscript images.

**[Browse the first segmentation batch](../segmentations/README.md)** · [Page index](../segmentations/pages.csv) · [Inventory and checksums](../segmentations/inventory.csv)

The first batch covers **nine shelfmarks, 2,106 segmented pages and 40,823 lines**. The PAGE XML files preserve line polygons and baselines from eScriptorium. The repository contains no manuscript images or transcription text in this batch. The counts describe the available exports and do not establish that a page has been reviewed.

For a small example, download [Sinai Arabic 11](../segmentations/sinai-ar-011.zip) and open `4v.xml` or `5r.xml`. To inspect an overlay, pair the XML with a local copy of the image named in the `Page` element, using the recorded pixel dimensions.

Run `python3 scripts/segmentations.py` from the repository root to verify the packages. See [the data notes](../segmentations/README.md) for coverage, source variants and limitations.
