#!/usr/bin/env python3
"""Calibrate a conservative line-correction policy from paired PAGE XML geometry.

Uses the previously spatially paired validation/raw lines. Its output is a
diagnostic model (per-line normalized boundary offsets) and a held-out test,
NOT automatically approved polygons. Uses PAGE XML ZIPs unchanged.
"""
import argparse,csv,io,json,statistics,zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
import numpy as np

def polygon_lines(blob):
    root=ET.fromstring(blob)
    d={}
    for elem in root.iter():
        if elem.tag.rsplit('}',1)[-1]!='TextLine':continue
        coords=next((c.get('points') for c in elem if c.tag.rsplit('}',1)[-1]=='Coords'),None)
        if not coords:continue
        try:
            pts=np.array([tuple(map(int,t.split(','))) for t in coords.split()],dtype=np.int32)
            if len(pts)>=3:d[elem.get('id')]=pts
        except (TypeError,ValueError):continue
    return d

def stats(a,b):
    ax,ay=a[:,0],a[:,1]; bx,by=b[:,0],b[:,1]
    height=max(1,int(ay.max()-ay.min()))
    return dict(top=(float(by.min())-float(ay.min()))/height,
                bottom=(float(by.max())-float(ay.max()))/height,
                left=(float(bx.min())-float(ax.min()))/height,
                right=(float(bx.max())-float(ax.max()))/height)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('validation_zip',type=Path)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('identity_csv',type=Path)
    p.add_argument('line_pairs_csv',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--test-fraction',type=float,default=.2)
    a=p.parse_args()
    if not 0<a.test_fraction<.5:p.error('test-fraction must be >0 and <0.5')
    a.output.mkdir(parents=True,exist_ok=True)
    with a.identity_csv.open(encoding='utf-8',newline='') as f:
        matches={(r['manuscript'],r['validation_folio']):r for r in csv.DictReader(f) if r['status']=='matched'}
    with a.line_pairs_csv.open(encoding='utf-8',newline='') as f: pairs=list(csv.DictReader(f))
    # Stable deterministic manuscript split: no page or scribe leakage between sets.
    manuscripts=sorted({r['manuscript'] for r in pairs})
    import hashlib
    test={m for m in manuscripts if int(hashlib.sha256(m.encode()).hexdigest()[:8],16)/0xffffffff<a.test_fraction}
    if not test and manuscripts:test={manuscripts[-1]}
    raw_cache={};val_cache={};line_cache={};samples=[];skipped=defaultdict(int)
    try:
        with zipfile.ZipFile(a.validation_zip) as outer:
            for r in pairs:
                key=(r['manuscript'],r['folio'])
                match=matches.get(key)
                if not match:skipped['unmatched_page']+=1;continue
                # Do not learn from ambiguous spatial pairs; low IoU may be split/merge.
                iou=float(r['polygon_iou'])
                if not .5<=iou<=.99:skipped['low_or_near_identical_iou']+=1;continue
                ve=match['validation_export'];archive=match['archive']
                if ve not in val_cache:val_cache[ve]=zipfile.ZipFile(io.BytesIO(outer.read(ve)))
                if archive not in raw_cache:raw_cache[archive]=zipfile.ZipFile(a.backup_dir/archive)
                vkey=(ve,r['folio']);rkey=(archive,match['xml_member'])
                try:
                    if vkey not in line_cache:line_cache[vkey]=polygon_lines(val_cache[ve].read(r['folio']))
                    if rkey not in line_cache:line_cache[rkey]=polygon_lines(raw_cache[archive].read(match['xml_member']))
                    v=line_cache[vkey][r['validation_line']]
                    o=line_cache[rkey][r['raw_line']]
                except (KeyError,ET.ParseError):
                    skipped['missing_polygon']+=1;continue
                value=stats(o,v)
                # Reject very large offsets as likely incorrect pairing.
                if max(abs(v) for v in value.values())>1.0:
                    skipped['large_displacement']+=1;continue
                samples.append(dict(manuscript=r['manuscript'],folio=r['folio'],iou=iou,
                                    split='test' if r['manuscript'] in test else 'train',**value))
    finally:
        for z in list(val_cache.values())+list(raw_cache.values()):z.close()
    train=[x for x in samples if x['split']=='train']
    held=[x for x in samples if x['split']=='test']
    model={}
    for key in ('top','bottom','left','right'):
        values=[x[key] for x in train]
        model[key]={'median':statistics.median(values) if values else None,
                    'q10':float(np.quantile(values,.1)) if values else None,
                    'q90':float(np.quantile(values,.9)) if values else None}
    policy={'status':'experimental_not_for_auto_export',
            'geometry':'normalized_bbox_offsets_not_polygon_ground_truth',
            'manuscript_holdout':sorted(test),
            'train_lines':len(train),'test_lines':len(held),
            'training_distribution':model,
            'skipped':dict(skipped),
            'notes':['This is calibration only: no automatic use of global bbox offsets.',
                     'Validation preferred based on limited visual review; not confirmed ground truth.',
                     'Final candidate correction must preserve all original mask pixels, avoid overlapping other lines, and require image-ink evidence.',
                     'Do not train on held-out manuscripts.']}
    (a.output/'calibration.json').write_text(json.dumps(policy,indent=2),encoding='utf-8')
    with (a.output/'line_offsets.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['manuscript','folio','iou','split','top','bottom','left','right'])
        w.writeheader();w.writerows(samples)
    print(json.dumps({'train_lines':len(train),'heldout_lines':len(held),'skipped':dict(skipped)},indent=2))
    print('Wrote',a.output/'calibration.json')
if __name__=='__main__':main()
