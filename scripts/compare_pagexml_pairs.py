#!/usr/bin/env python3
"""Compare paired original/corrected PAGE XML exports without changing them.

Pairs files by manuscript-relative filename, lines by stable line ID.
Outputs per-line geometry changes and unmatched IDs for supervised inspection.
Requires: numpy, opencv-python-headless.
"""
import argparse
import csv
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
import cv2

def tag(s): return s.rsplit('}',1)[-1]

def parse(path):
    root=ET.parse(path).getroot()
    page=next((e for e in root.iter() if tag(e.tag)=='Page'),None)
    if page is None: raise ValueError('Missing Page')
    dims=(int(page.attrib['imageHeight']),int(page.attrib['imageWidth']))
    lines={}
    for line in root.iter():
        if tag(line.tag)!='TextLine': continue
        lid=line.get('id')
        c=next((x for x in line if tag(x.tag)=='Coords'),None)
        if not lid or c is None or not c.get('points'):continue
        if lid in lines:raise ValueError(f'Duplicate line ID {lid}')
        pts=np.array([tuple(map(int,p.split(','))) for p in c.get('points').split()],np.int32)
        lines[lid]=pts
    return dims,lines

def compare(a,b,shape):
    pts=np.vstack((a,b)); x0=max(0,int(pts[:,0].min())-2)
    y0=max(0,int(pts[:,1].min())-2)
    x1=min(shape[1],int(pts[:,0].max())+3)
    y1=min(shape[0],int(pts[:,1].max())+3)
    if x0>=x1 or y0>=y1:raise ValueError('Invalid line polygon bounds')
    ma=np.zeros((y1-y0,x1-x0),np.uint8)
    mb=np.zeros_like(ma)
    cv2.fillPoly(ma,[a-[x0,y0]],1)
    cv2.fillPoly(mb,[b-[x0,y0]],1)
    inter=int(np.count_nonzero(ma&mb))
    old=int(np.count_nonzero(ma))
    new=int(np.count_nonzero(mb))
    union=old+new-inter
    return dict(original_pixels=old,corrected_pixels=new,
                added_pixels=new-inter,removed_pixels=old-inter,
                intersection_over_union=round(inter/union,6) if union else 1.0,
                original_bbox=[int(a[:,0].min()),int(a[:,1].min()),int(a[:,0].max()),int(a[:,1].max())],
                corrected_bbox=[int(b[:,0].min()),int(b[:,1].min()),int(b[:,0].max()),int(b[:,1].max())])

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('raw',type=Path,help='Raw PAGE XML root, manuscript subdirectories')
    ap.add_argument('corrected',type=Path,help='Corrected PAGE XML root with matching relative paths')
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    rows=[]; issues=[]
    for path in sorted(args.raw.rglob('*.xml')):
        rel=path.relative_to(args.raw)
        cp=args.corrected/rel
        if not cp.is_file():
            issues.append(dict(file=str(rel),problem='missing_corrected_xml'))
            continue
        try:
            shape,old=parse(path)
            shape2,new=parse(cp)
            if shape!=shape2:
                issues.append(dict(file=str(rel),problem='dimension_mismatch',raw=shape,corrected=shape2))
                continue
            for lid in sorted(old.keys()|new.keys()):
                if lid not in old or lid not in new:
                    issues.append(dict(file=str(rel),line_id=lid,problem='unmatched_line_id',
                                       in_raw=lid in old,in_corrected=lid in new))
                    continue
                m=compare(old[lid],new[lid],shape)
                rows.append(dict(manuscript=rel.parts[0] if len(rel.parts)>1 else 'unassigned',
                                 page=str(rel),line_id=lid,changed=m['added_pixels']+m['removed_pixels']>0,**m))
        except (OSError,ValueError,ET.ParseError,cv2.error) as exc:
            issues.append(dict(file=str(rel),problem='parse_or_geometry_error',error=str(exc)))
    fields=['manuscript','page','line_id','changed','original_pixels','corrected_pixels','added_pixels','removed_pixels','intersection_over_union','original_bbox','corrected_bbox']
    with (args.output/'line_comparisons.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)
    (args.output/'issues.json').write_text(json.dumps(issues,indent=2,ensure_ascii=False),encoding='utf-8')
    manuscripts=sorted({r['manuscript'] for r in rows})
    summary={'paired_pages':len(set(r['page'] for r in rows)),
             'paired_lines':len(rows),'changed_lines':sum(r['changed'] for r in rows),
             'manuscripts':len(manuscripts),'issue_count':len(issues)}
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2))
    print('NOTE: stable line IDs assumed. Unmatched/renamed lines require manual or geometric alignment before learning patterns.')

if __name__=='__main__':main()
