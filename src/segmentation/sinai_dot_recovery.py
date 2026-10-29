#!/usr/bin/env python3
"""Conservative image-based dot recovery in existing PAGE XML line polygons.

Creates *candidate* PAGE XML, reports, and before/after image overlays.
Never modifies input sources, transcriptions, line IDs, or baselines.
Only accepts small, disconnected near-boundary ink components into a proposed
localized contour extension, rejecting candidates that touch another line's exclusion mask.
All output is unreviewed. Requires Pillow, numpy and opencv-python.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

Image.MAX_IMAGE_PIXELS = 400_000_000


def local(tag):
    return tag.rsplit('}', 1)[-1]


def first_child(elem, name):
    return next((c for c in elem if local(c.tag) == name), None)


def read_points(elem):
    c = first_child(elem, 'Coords')
    if c is None or not c.get('points'):
        return None
    try:
        return np.array([tuple(map(int, s.split(','))) for s in c.get('points').split()], dtype=np.int32)
    except (TypeError, ValueError):
        return None


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def process(row, outdir, margin, max_fraction, area_fraction, threshold_offset):
    source_xml, source_image = Path(row['selected_xml']), Path(row['selected_image'])
    if not source_xml.is_file() or not source_image.is_file():
        raise FileNotFoundError('Input image/XML not found')
    tree = ET.parse(source_xml)
    page = next((e for e in tree.iter() if local(e.tag) == 'Page'), None)
    if page is None:
        raise ValueError('PAGE XML has no Page element')
    with Image.open(source_image) as im:
        rgb = ImageOps.exif_transpose(im).convert('RGB')
    image = np.asarray(rgb)
    H, W = image.shape[:2]
    if (W, H) != (int(page.get('imageWidth')), int(page.get('imageHeight'))):
        raise ValueError('PAGE dimension mismatch')
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    # Otsu binarization inside a local crop: ink is dark.
    all_lines = []
    for line in page.iter():
        if local(line.tag) != 'TextLine':
            continue
        pts = read_points(line)
        if pts is not None and len(pts) >= 3:
            all_lines.append((line, pts))
    # Exclusion masks of every other line, slightly enlarged to protect neighboring ink.
    occupied = np.zeros((H, W), np.uint16)
    for idx, (_, pts) in enumerate(all_lines, start=1):
        if idx >= np.iinfo(np.uint16).max:
            raise ValueError('Too many line polygons')
        cv2.fillPoly(occupied, [pts], idx)
    records = []
    original_shapes, proposed_shapes = [], []
    for idx, (line, pts) in enumerate(all_lines, start=1):
        x, y, w, h = cv2.boundingRect(pts)
        identifier = line.get('id', f'line_{idx}')
        if w < 12 or h < 5:
            continue
        # The expansion budget is limited to a small fraction of this line's height.
        reach = max(2, min(margin, int(round(h * max_fraction))))
        x0, y0 = max(0, x-reach-3), max(0, y-reach-3)
        x1, y1 = min(W, x+w+reach+3), min(H, y+h+reach+3)
        crop = gray[y0:y1, x0:x1]
        local_pts = pts - np.array([x0, y0])
        original = np.zeros(crop.shape, np.uint8)
        cv2.fillPoly(original, [local_pts], 255)
        # Adaptive local threshold handles different manuscript backgrounds.
        otsu, binary = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        cutoff = max(0, min(255, round(otsu + threshold_offset)))
        _, binary = cv2.threshold(crop, cutoff, 255, cv2.THRESH_BINARY_INV)
        n, labels, stats, centroids = cv2.connectedComponentsWithStats(binary, 8)
        distances = cv2.distanceTransform(255-original, cv2.DIST_L2, 3)
        # Keep other line polygons off limits; even near-border candidates are not safe.
        other = ((occupied[y0:y1, x0:x1] != 0) & (occupied[y0:y1, x0:x1] != idx)).astype(np.uint8)
        exclusion = cv2.dilate(other, np.ones((5, 5), np.uint8))
        accepted = []
        accepted_pixels = []
        reasons = {'large': 0, 'not_outside': 0, 'too_far': 0, 'other_line': 0, 'horizontal_outside': 0}
        for component in range(1, n):
            cx, cy, cw, ch, area = stats[component]
            if area < 2 or area > max(6, area_fraction*h*h) or cw > 0.85*h or ch > 0.85*h:
                reasons['large'] += 1
                continue
            comp = labels[cy:cy+ch, cx:cx+cw] == component
            outside = comp & (original[cy:cy+ch, cx:cx+cw] == 0)
            if np.count_nonzero(outside) < 0.70 * area:
                reasons['not_outside'] += 1
                continue
            # Conservative: dot should sit above/below *inside* the line's span,
            # not extend the page's text block left or right.
            global_x = (cx + cw/2) + x0
            if not (x + 0.05*w <= global_x <= x + 0.95*w):
                reasons['horizontal_outside'] += 1
                continue
            d = distances[cy:cy+ch, cx:cx+cw][outside]
            if d.size == 0 or d.min() > reach or d.max() > reach + 2:
                reasons['too_far'] += 1
                continue
            if np.any(exclusion[cy:cy+ch, cx:cx+cw][comp]):
                reasons['other_line'] += 1
                continue
            pixels_y, pixels_x = np.where(comp)
            pixels_x = pixels_x + cx + x0
            pixels_y = pixels_y + cy + y0
            accepted_pixels.append(np.stack([pixels_x, pixels_y], axis=1))
            accepted.append({'centroid': [round(float(centroids[component][0]+x0), 1), round(float(centroids[component][1]+y0), 1)], 'area_px': int(area), 'nearest_distance_px': round(float(d.min()), 2)})
        original_shapes.append(pts)
        if not accepted:
            proposed_shapes.append(pts)
            continue
        # Local connected-mask extension: preserve the original polygon interior.
        # Attach each candidate through the shortest short bridge to the old mask,
        # rather than rebuilding the whole line as a convex hull.
        old_mask = original.copy()
        new_mask = original.copy()
        accepted_local = []
        rejected_local = []
        for candidate, coords in zip(accepted, accepted_pixels):
            component_mask = np.zeros(crop.shape, np.uint8)
            coords_local = coords - np.array([x0, y0])
            component_mask[coords_local[:, 1], coords_local[:, 0]] = 255
            # Locate nearest current polygon pixel to candidate using distance transform.
            dist = cv2.distanceTransform(255-new_mask, cv2.DIST_L2, 3)
            ys, xs = np.where(component_mask > 0)
            closest = int(np.argmin(dist[ys, xs]))
            px, py = int(xs[closest]), int(ys[closest])
            # Find nearest interior pixel via a small local search, not a global hull.
            radius = max(3, reach+3)
            ya, yb = max(0, py-radius), min(new_mask.shape[0], py+radius+1)
            xa, xb = max(0, px-radius), min(new_mask.shape[1], px+radius+1)
            oy, ox = np.where(new_mask[ya:yb,xa:xb] > 0)
            if len(oy)==0:
                rejected_local.append({**candidate, "reason":"no_nearby_polygon"})
                continue
            ox, oy = ox+xa, oy+ya
            closest_old = int(np.argmin((ox-px)**2+(oy-py)**2))
            qx, qy = int(ox[closest_old]), int(oy[closest_old])
            trial = new_mask.copy()
            # A one-pixel bridge gives a connected polygon and minimizes added background.
            cv2.line(trial, (px,py), (qx,qy), 255, thickness=2)
            trial[component_mask != 0] = 255
            added_trial = (trial > 0) & (old_mask == 0)
            overlap = int(np.count_nonzero(added_trial & (exclusion != 0)))
            if overlap:
                rejected_local.append({**candidate, "reason":"neighbor_exclusion_overlap", "overlap_pixels":overlap})
                continue
            if np.count_nonzero(added_trial) > max(30, int(.25*np.count_nonzero(old_mask))):
                rejected_local.append({**candidate, "reason":"area_budget_exceeded"})
                continue
            new_mask = trial
            accepted_local.append(candidate)
        if not accepted_local:
            proposed_shapes.append(pts)
            records.append({'line_id':identifier,'status':'rejected_by_safeguard',
                            'components':accepted,'rejections':rejected_local,
                            'reason':'All candidate components failed localized safeguards'})
            continue
        # Raster contour extraction can contract the original polygon at sharp
        # corners. Try the unmodified union first, then minimal outward padding.
        # Never approve a shape that loses any source coverage or touches
        # neighboring line exclusions. This is deliberately fail-closed.
        best = None
        attempts = []
        for pad in (0, 1, 2, 3):
            raster = new_mask if pad == 0 else cv2.dilate(
                new_mask, np.ones((2 * pad + 1, 2 * pad + 1), np.uint8))
            contours, _ = cv2.findContours(
                raster, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            if len(contours) != 1:
                attempts.append({'padding': pad, 'reason': 'disconnected_contours',
                                 'contour_count': len(contours)})
                continue
            shape_try = contours[0].reshape(-1, 2)
            if len(shape_try) < 3:
                attempts.append({'padding': pad, 'reason': 'degenerate_contour'})
                continue
            mask_try = np.zeros_like(old_mask)
            cv2.fillPoly(mask_try, [shape_try], 255)
            added_try = (mask_try != 0) & (old_mask == 0)
            overlap_try = int(np.count_nonzero(added_try & (exclusion != 0)))
            removed_try = int(np.count_nonzero((old_mask != 0) & (mask_try == 0)))
            growth_try = int(np.count_nonzero(added_try))
            attempts.append({'padding': pad, 'reason': 'final_contour_safeguard',
                             'exclusion_overlap_pixels': overlap_try,
                             'removed_original_pixels': removed_try,
                             'added_polygon_pixels': growth_try})
            if removed_try or overlap_try or growth_try > max(30, int(.25 * np.count_nonzero(old_mask))):
                continue
            best = (shape_try, growth_try, pad)
            break
        if best is None:
            proposed_shapes.append(pts)
            records.append({'line_id': identifier, 'status': 'rejected_by_safeguard',
                            'components': accepted, 'rejections': rejected_local,
                            'reason': 'no_safe_lossless_contour',
                            'contour_attempts': attempts})
            continue
        shape, area_growth, padding_used = best
        global_shape = shape + np.array([x0,y0])
        c = first_child(line,'Coords')
        c.set('points',' '.join(f'{int(a)},{int(b)}' for a,b in global_shape))
        proposed_shapes.append(global_shape)
        records.append({'line_id':identifier,'status':'candidate_review_required',
                        'components':accepted_local,'rejections':rejected_local,
                        'added_polygon_pixels':area_growth,'contour_padding_px':padding_used,
                        'old_points':pts.tolist(),
                        'new_points':global_shape.tolist()})
    doc_id = str(row['document_id'])
    stem = Path(row['page']).stem
    ident = f'doc{doc_id}_{stem}'
    for dirname in ('proposed_pagexml','overlays'):
        (outdir / dirname).mkdir(parents=True, exist_ok=True)
    xml_out = outdir / 'proposed_pagexml' / (ident + '.xml')
    tree.write(xml_out, encoding='utf-8', xml_declaration=True)
    # Color-coded original and proposal contour; no changes to source image.
    thumb = rgb.copy()
    if thumb.width > 1800:
        thumb.thumbnail((1800, 100000), Image.Resampling.LANCZOS)
    factor = thumb.width / W
    drawing = ImageDraw.Draw(thumb, 'RGBA')
    for pts in original_shapes:
        xy = [(round(int(a)*factor), round(int(b)*factor)) for a, b in pts]
        drawing.line(xy + [xy[0]], fill=(215, 40, 40, 210), width=2)
    for pts in proposed_shapes:
        xy = [(round(int(a)*factor), round(int(b)*factor)) for a, b in pts]
        drawing.line(xy + [xy[0]], fill=(10, 170, 70, 210), width=2)
    overlay = outdir / 'overlays' / (ident + '.jpg')
    thumb.save(overlay, quality=89)
    return {'document_id': doc_id, 'page': row['page'], 'source_xml': str(source_xml), 'source_image': str(source_image), 'source_xml_sha256': sha(source_xml), 'source_image_sha256': sha(source_image), 'proposed_xml': str(xml_out), 'overlay': str(overlay), 'candidate_lines': sum(r['status']=='candidate_review_required' for r in records), 'rejected_lines': sum(r['status']=='rejected_by_safeguard' for r in records), 'line_proposals': records}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--documents', nargs='*', help='eScriptorium document IDs; default all')
    p.add_argument('--margin', type=int, default=12, help='absolute max distance in px')
    p.add_argument('--max-height-fraction', type=float, default=.40)
    p.add_argument('--max-component-area', type=float, default=.10, help='component area <= fraction of squared line height')
    p.add_argument('--threshold-offset', type=int, default=0)
    args = p.parse_args()
    if args.output.resolve() == args.manifest.parent.resolve():
        p.error('Output must be separate from input directory')
    with args.manifest.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if args.documents:
        rows = [r for r in rows if r['document_id'] in args.documents]
    args.output.mkdir(parents=True, exist_ok=True)
    result, failures = [], []
    for row in rows:
        try:
            r = process(row, args.output, args.margin, args.max_height_fraction, args.max_component_area, args.threshold_offset)
            result.append(r)
            print(f"doc {r['document_id']} {r['page']}: {r['candidate_lines']} candidates, {r['rejected_lines']} safeguards")
        except Exception as e:
            failures.append({'document_id': row.get('document_id'), 'page': row.get('page'), 'error': repr(e)})
            print('ERROR', row.get('document_id'), row.get('page'), e)
    report = {'status': 'unreviewed_proposals', 'algorithm': 'small-component-local-extension-v3', 'pages': result, 'failures': failures}
    (args.output / 'proposals.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"Processed {len(result)}/{len(rows)}; failures {len(failures)}. Report: {args.output / 'proposals.json'}")

if __name__ == '__main__':
    main()