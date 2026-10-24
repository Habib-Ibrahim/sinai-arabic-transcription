#!/usr/bin/env python3
"""Audit v3 polygon expansions against image pixels (read-only).

Usage:
 python scripts/audit_dot_recovery.py data/dot_recovery_pilot_v3/proposals.json
Writes CSV next to proposal report; no segmentation changes.
"""
import argparse
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps


def name(e):
    return e.tag.rsplit("}", 1)[-1]


def masks(path, shape):
    result = {}
    root = ET.parse(path).getroot()
    for line in root.iter():
        if name(line) != "TextLine":
            continue
        coords = next((e for e in line if name(e) == "Coords"), None)
        if coords is None or not coords.get("points"):
            continue
        pts = np.array([list(map(int, p.split(","))) for p in coords.get("points").split()], np.int32)
        mask = np.zeros(shape, np.uint8)
        cv2.fillPoly(mask, [pts], 1)
        result[line.get("id")] = mask
    return result


def audit(report_path):
    report = json.loads(report_path.read_text(encoding="utf-8"))
    rows = []
    for page in report["pages"]:
        original_xml = Path(page["source_xml"])
        candidate_xml = Path(page["proposed_xml"])
        with Image.open(page["source_image"]) as im:
            gray = np.asarray(ImageOps.exif_transpose(im).convert("L"))
        orig = masks(original_xml, gray.shape)
        new = masks(candidate_xml, gray.shape)
        for proposal in page.get("line_proposals", []):
            if proposal.get("status") != "candidate_review_required":
                continue
            line_id = proposal["line_id"]
            if line_id not in orig or line_id not in new:
                continue
            old_mask, new_mask = orig[line_id], new[line_id]
            added = (new_mask != 0) & (old_mask == 0)
            lost = (old_mask != 0) & (new_mask == 0)
            ys, xs = np.where((old_mask != 0) | (new_mask != 0))
            if not len(xs):
                continue
            x0, x1 = max(0, int(xs.min())-12), min(gray.shape[1], int(xs.max())+13)
            y0, y1 = max(0, int(ys.min())-12), min(gray.shape[0], int(ys.max())+13)
            crop = gray[y0:y1, x0:x1]
            threshold, _ = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
            dark = gray <= threshold
            added_count = int(added.sum())
            ink_count = int(np.count_nonzero(added & dark))
            rows.append({
                "document_id": page["document_id"],
                "page": page["page"],
                "line_id": line_id,
                "added_polygon_pixels": added_count,
                "added_dark_pixels": ink_count,
                "dark_fraction_of_added": round(ink_count / added_count, 4) if added_count else 0,
                "removed_original_pixels": int(lost.sum()),
                "proposed_components": len(proposal.get("components", [])),
                "contour_padding_px": proposal.get("contour_padding_px"),
                "threshold_otsu": round(float(threshold), 1),
            })
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    rows = audit(args.report)
    out = args.report.with_name("ink_coverage_audit.csv")
    with out.open("w", newline="", encoding="utf-8") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    print(f"Audited {len(rows)} candidate lines; CSV: {out}")
    for doc in sorted({str(r["document_id"]) for r in rows}, key=lambda x:int(x) if x.isdigit() else x):
        group = [r for r in rows if str(r["document_id"]) == doc]
        area = sum(r["added_polygon_pixels"] for r in group)
        ink = sum(r["added_dark_pixels"] for r in group)
        lost = sum(r["removed_original_pixels"] for r in group)
        print(f"Document {doc}: added area {area} px, dark pixels {ink} ({100*ink/area:.1f}%), lost original pixels {lost}")
    print("Dark-pixel fractions are approximate image diagnostics, not verified dots.")


if __name__ == "__main__":
    main()
