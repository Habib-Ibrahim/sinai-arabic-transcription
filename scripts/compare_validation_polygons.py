#!/usr/bin/env python3
"""Compare validation vs Project 6 PAGE XML by spatial geometry, ignoring line IDs.

Requires identity_matches.csv from match_validation_by_shelfmark.py.
Leaves archives untouched. Records bbox-based candidate pairs and mask IoU.
"""
import argparse,csv,io,json,zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
import cv2,numpy as np

def geometry(raw):
    root=ET.fromstring(raw)
    page=next(e for e in root.iter() if e.tag.rsplit('}',1)[-1]=='Page')
    shape=int(page.get('imageHeight')),int(page.get('imageWidth'))
    lines=[]
    for e in root.iter():
        if e.tag.rsplit('}',1)[-1]!='TextLine':continue
        c=next((x.get('points') for x in e if x.tag.rsplit('}',1)[-1]=='Coords'),None)
        if not c:continue
        try:
            pts=np.array([list(map(int,p.split(','))) for p in c.split()],dtype=np.int32)
            if len(pts)>=3:lines.append((e.get('id'),pts))
        except ValueError:continue
    return shape,lines

def intersection_union(a,b):
    p=np.vstack((a,b));x0=int(p[:,0].min());y0=int(p[:,1].min())
    x1=int(p[:,0].max());y1=int(p[:,1].max())
    w=x1-x0+3;h=y1-y0+3
    if w<=0 or h<=0 or w*h>50_000_000:return 0,0,0
    ma=np.zeros((h,w),np.uint8);mb=ma.copy()
    shift=np.array([x0,y0])
    cv2.fillPoly(ma,[a-shift],1);cv2.fillPoly(mb,[b-shift],1)
    aa=int(np.count_nonzero(ma));bb=int(np.count_nonzero(mb))
    intersect=int(np.count_nonzero(ma&mb))
    return intersect,aa+bb-intersect,aa+bb-2*intersect

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('validation_zip',type=Path)
    ap.add_argument('backup_dir',type=Path)
    ap.add_argument('identity_csv',type=Path)
    ap.add_argument('out',type=Path)
    args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with args.identity_csv.open(encoding='utf8',newline='') as f:
        rows=[r for r in csv.DictReader(f) if r['status']=='matched']
    rawz={}; valz={}; pairs=[]; stats=[]
    try:
        with zipfile.ZipFile(args.validation_zip) as outer:
            for row in rows:
                ve=row['validation_export']
                if ve not in valz:valz[ve]=zipfile.ZipFile(io.BytesIO(outer.read(ve)))
                ar=row['archive']
                if ar not in rawz:rawz[ar]=zipfile.ZipFile(args.backup_dir/ar)
                try:
                    vs,vl=geometry(valz[ve].read(row['validation_folio']))
                    rs,rl=geometry(rawz[ar].read(row['xml_member']))
                    if vs!=rs:raise ValueError('dimension mismatch')
                except (KeyError,ValueError,ET.ParseError) as exc:
                    stats.append(dict(manuscript=row['manuscript'],folio=row['validation_folio'],status=str(exc)))
                    continue
                candidates=[]
                for i,(vi,vp) in enumerate(vl):
                    for j,(ri,rp) in enumerate(rl):
                        inter,union,diff=intersection_union(vp,rp)
                        if inter:
                            candidates.append((inter/union,i,j,inter,union,diff))
                usedv=set();usedr=set();matches=[]
                for iou,i,j,inter,union,diff in sorted(candidates,reverse=True):
                    if i in usedv or j in usedr:continue
                    usedv.add(i);usedr.add(j);matches.append((iou,i,j,inter,union,diff))
                for iou,i,j,inter,union,diff in matches:
                    pairs.append(dict(manuscript=row['manuscript'],folio=row['validation_folio'],
                       validation_line=vl[i][0],raw_line=rl[j][0],
                       polygon_iou=round(iou,6),symmetric_difference_pixels=diff))
                stats.append(dict(manuscript=row['manuscript'],folio=row['validation_folio'],status='compared',
                    validation_lines=len(vl),raw_lines=len(rl),spatial_pairs=len(matches),
                    unmatched_validation_lines=len(vl)-len(usedv),
                    unmatched_raw_lines=len(rl)-len(usedr),
                    differing_pairs=sum(x[5]>0 for x in matches),
                    mean_iou=round(sum(x[0] for x in matches)/len(matches),5) if matches else 0))
    finally:
        for z in list(rawz.values())+list(valz.values()):z.close()
    for file,items in [('page_comparisons.csv',stats),('line_pairs.csv',pairs)]:
        path=args.out/file
        if not items:continue
        keys=sorted(set().union(*(x.keys() for x in items)))
        with path.open('w',newline='',encoding='utf8') as f:
            writer=csv.DictWriter(f,fieldnames=keys);writer.writeheader();writer.writerows(items)
    summary=dict(compared_pages=sum(x['status']=='compared' for x in stats),
                 paired_lines=len(pairs),
                 changed_line_pairs=sum(x['symmetric_difference_pixels']>0 for x in pairs),
                 unmatched_raw_lines=sum(x.get('unmatched_raw_lines',0) for x in stats),
                 unmatched_validation_lines=sum(x.get('unmatched_validation_lines',0) for x in stats))
    (args.out/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
    print('NOTE: greedy IoU matches are candidates, not confirmed line correspondences.')
    print('Unmatched lines require further split/merge/marginalia review.')

if __name__=='__main__':main()
