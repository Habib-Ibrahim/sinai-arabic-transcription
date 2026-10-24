"""Conservative, reversible first-pass PAGE-XML geometry/transcription proposals.

Usage: python3 -m sinai_htr.audit INPUT_DIR OUTPUT_DIR
No source data is modified. Outputs: proposals.json and proposed PAGE XML copies.
"""
from __future__ import annotations
import argparse
import copy
import json
import math
import statistics
import xml.etree.ElementTree as ET
from pathlib import Path

def tagname(node):
    return node.tag.rsplit("}", 1)[-1]

def children(node, name):
    return [x for x in node if tagname(x) == name]

def child(node, name):
    return next(iter(children(node, name)), None)

def points_read(coords):
    if coords is None or not coords.get("points"):
        return []
    return [tuple(map(int, p.split(","))) for p in coords.get("points").split()]

def bounds(points):
    return (min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points))

def text_of(line):
    for eq in children(line, "TextEquiv"):
        u = child(eq, "Unicode")
        if u is not None and u.text:
            return u.text
    return ""

def lines_in_regions(root):
    for region in root.iter():
        if tagname(region) != "TextRegion":
            continue
        lines = []
        for l in region.iter():
            if tagname(l) != "TextLine":
                continue
            coords = child(l, "Coords")
            pts = points_read(coords)
            if pts:
                lines.append((l, coords, pts, bounds(pts)))
        if lines:
            yield region, lines

def evaluate(tree, edge_ratio=0.65, max_extension=40):
    """Propose small inward-edge repairs; no guessed replacement readings."""
    proposals = []
    page = next((x for x in tree.getroot().iter() if tagname(x) == "Page"), None)
    page_w = int(page.get("imageWidth", "0")) if page is not None else 0
    page_h = int(page.get("imageHeight", "0")) if page is not None else 0
    for region, records in lines_in_regions(tree.getroot()):
        # Only compare near-horizontal body lines in the same region.
        widths = [b[2]-b[0] for _,_,_,b in records if b[2]-b[0] > 0]
        if len(widths) < 4:
            continue
        med_width = statistics.median(widths)
        broad = [r for r in records if r[3][2]-r[3][0] >= edge_ratio*med_width]
        if len(broad) < 3:
            continue
        left_edge = statistics.median(r[3][0] for r in broad)
        right_edge = statistics.median(r[3][2] for r in broad)
        for line, coords, pts, b in records:
            line_id = line.get("id") or "(unidentified)"
            txt = text_of(line)
            if not txt.strip():
                proposals.append({"line_id":line_id,"type":"transcription_review",
                    "reason":"Line lacks Unicode transcription","status":"review_required"})
            if b[2]-b[0] < edge_ratio*med_width:
                proposals.append({"line_id":line_id,"type":"geometry_review",
                    "reason":"Narrow line relative to region median; may be title, short line, marginalia, or truncated polygon",
                    "bbox":b,"status":"review_required"})
                continue
            # Conservative geometric hints: never treat median boundaries as ink evidence.
            for side, observed, target in (("left",b[0],left_edge),("right",b[2],right_edge)):
                delta = observed-target if side=="left" else target-observed
                if 4 <= delta <= max_extension:
                    # This is a flagged suggestion only; no modification to original contour.
                    proposals.append({"line_id":line_id,"type":"edge_extension_proposal",
                        "side":side,"suggested_edge_x":int(round(target)),
                        "observed_edge_x":observed,"distance_px":int(round(delta)),
                        "reason":"Line edge is inset relative to other wide lines of this region",
                        "status":"review_required"})
            if page_w and (b[0] < 0 or b[2] >= page_w):
                proposals.append({"line_id":line_id,"type":"geometry_review",
                    "reason":"Polygon exceeds image width","bbox":b,"status":"review_required"})
            if page_h and (b[1] < 0 or b[3] >= page_h):
                proposals.append({"line_id":line_id,"type":"geometry_review",
                    "reason":"Polygon exceeds image height","bbox":b,"status":"review_required"})
            if "\u0640" in txt:
                proposals.append({"line_id":line_id,"type":"transcription_review",
                    "reason":"Tatweel present: verify if ornamental stroke or HTR artifact",
                    "original_text":txt,"status":"review_required"})
    return proposals

def run(input_dir, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(set(input_dir.rglob("*.xml")) | set(input_dir.rglob("*.XML")))
    summary = {"files":len(files),"proposals":0,"pages":[]}
    for file in files:
        relative = file.relative_to(input_dir)
        try:
            tree = ET.parse(file)
            proposals = evaluate(tree)
            # Output XML is an unchanged reference copy: proposals never silently change source.
            target = output_dir/"pagexml"/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            tree.write(target, encoding="utf-8", xml_declaration=True)
            report = output_dir/"reports"/relative.with_suffix(".json")
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(json.dumps({"source":str(relative),"proposals":proposals},
                ensure_ascii=False,indent=2),encoding="utf-8")
            summary["pages"].append({"file":str(relative),"proposals":len(proposals)})
            summary["proposals"] += len(proposals)
        except (ET.ParseError, ValueError, OSError) as exc:
            summary["pages"].append({"file":str(relative),"error":str(exc)})
    (output_dir/"summary.json").write_text(
        json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    return summary

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--edge-ratio",type=float,default=0.65,
                    help="Reserved for future calibrated runs")
    args=ap.parse_args()
    if not args.input.is_dir():
        ap.error("Input must be a directory of PAGE XML files")
    print(json.dumps(run(args.input,args.output),ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
