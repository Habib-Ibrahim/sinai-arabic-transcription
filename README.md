# Sinai Arabic HTR

A reversible, manuscript-aware workflow for auditing and eventually correcting segmentation and HTR transcription of first pages from the Sinai Arabic Collection.

## Design
- Keep original eScriptorium/Kraken PAGE XML and page images unchanged.
- Run automated image/geometry analysis on **existing** line polygons; avoid resegmenting from scratch.
- Generate explicit, versioned proposals and record human acceptance or rejection.
- Keep transcription suggestions separate from verified scholarly readings, preserving historical Arabic orthography.
- Integrate later with AGAPET, MIRAAT and ABDALMASIH.

## First-page source files
Put exported first-page PAGE XML in `data/raw/<shelfmark>/<page>.xml`. Put corresponding images in `data/images/<shelfmark>/` locally, or retain IIIF references in a manifest. Do not upload manuscripts or large image dumps without checking rights and storage requirements. The raw and working folders are ignored by Git.

## Run the initial audit
Python 3.10+; no additional dependencies:

```bash
git clone https://github.com/Habib-Ibrahim/sinai-arabic-htr.git
cd sinai-arabic-htr
PYTHONPATH=src python3 -m sinai_htr.audit data/raw data/work
python3 -m unittest discover -s tests -v
```

The audit creates a JSON report per PAGE XML and a summary. It also writes unchanged XML reference copies in `data/work/pagexml/`. The initial version **flags suspected errors** rather than applying them automatically.

## Audited cases
- TextLine polygons with missing Unicode transcription
- Possible short/split/truncated lines compared with lines in the same text region
- Small left/right edge insets relative to neighboring wide lines
- Coordinates outside page bounds and suspicious tatweel characters

These flags do not establish actual errors; e.g., a short final line is not necessarily truncated.

## Next phases
1. Couple images and XML, distinguish main text from vertical/horizontal marginalia, join split lines and refine contours using ink evidence.
2. Provide side-by-side original/proposed review with accept/reject and complete edit provenance.
3. Use AGAPET alternatives, historical Arabic lexical evidence and ABDALMASIH to suggest readings; never replace source transcription silently.
4. Evaluate against reviewed ground truth with segmentation quality, CER and WER separately for each manuscript and copyist.

The existing Sinai segmentation-corrector experiments should be integrated and evaluated before introducing a new segmentation model.
