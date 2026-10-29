#!/usr/bin/env python3
"""Rank risk cases from existing Project 6 mask audit and make side-by-side line crops.

No recalculation, no source modifications. Draw original (blue) and candidate
(orange) polygons around the same line, with neighboring original lines in gray.
Risk prioritization is heuristic; visual examination decides whether to accept.
"""
import argparse,csv,json,zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
import cv2
import numpy as np

def local(tag):return tag.rsplit('}',1)[-1]
def read_polys(blob):
    root=ET.fromstring(blob)
    result={}
    for node in root.iter():
        if local(node.tag)!='TextLine' or not node.get('id'):continue
        c=next((x for x in node if local(x.tag)=='Coords'),None)
        if c is None or not c.get('points'):continue
        try:
            pts=np.array([[int(float(a)),int(float(b))] for a,b in
                          (pair.split(',') for pair in c.get('points').split())],dtype=np.int32)
            if len(pts)>=3:result[node.get('id')]=pts
        except (ValueError,TypeError):continue
    return result

def score(row):
    area=float(row['area_ratio'])
    overlap=int(row['overlap_increase_px'])
    lost=int(row['lost_ink_pixels'])
    added=int(row['added_ink_pixels'])
    iou=float(row['iou'] or 0)
    # Priority: neighbor encroachment + loss + exceptional geometric change.
    # Avoid bias purely toward long lines by including fractions.
    return (min(overlap,3000)/100 + min(lost,1500)/50
            + min(overlap/max(1,int(row['area_candidate'])),1)*60
            + min(lost/max(1,lost+added),1)*25
            + max(0,1-iou)*15
            + min(abs(np.log(max(area,1e-5))),3)*5)

def draw(img,focus,neighbors,color):
    out=img.copy()
    for poly in neighbors:
        cv2.polylines(out,[poly],True,(145,145,145),2,cv2.LINE_AA)
    cv2.polylines(out,[focus],True,color,3,cv2.LINE_AA)
    return out

def crop_rect(old,new,shape,pad=95):
    H,W=shape[:2]
    pts=np.concatenate([old,new])
    x0=max(0,int(pts[:,0].min())-pad); x1=min(W,int(pts[:,0].max())+pad+1)
    y0=max(0,int(pts[:,1].min())-pad); y1=min(H,int(pts[:,1].max())+pad+1)
    return x0,y0,x1,y1

def compose(img,orig,cand,neighbors,r,title):
    x0,y0,x1,y1=r
    if x1<=x0 or y1<=y0:return None
    base=img[y0:y1,x0:x1]
    shift=np.array([x0,y0])
    near=[p-shift for p in neighbors if np.any((p[:,0]>=x0)&(p[:,0]<x1)) and np.any((p[:,1]>=y0)&(p[:,1]<y1))]
    left=draw(base,orig-shift,near,(255,0,0))
    right=draw(base,cand-shift,near,(0,155,255))
    top=45
    hh,ww=base.shape[:2]
    canvas=np.full((hh+top,ww*2,3),245,np.uint8)
    canvas[top:,:ww]=left
    canvas[top:,ww:]=right
    cv2.putText(canvas,'ORIGINAL (blue)',(15,29),cv2.FONT_HERSHEY_SIMPLEX,.8,(30,30,30),2,cv2.LINE_AA)
    cv2.putText(canvas,'CANDIDATE (orange)',(ww+15,29),cv2.FONT_HERSHEY_SIMPLEX,.8,(30,30,30),2,cv2.LINE_AA)
    if canvas.shape[1]>2800:
        scale=2800/canvas.shape[1]
        canvas=cv2.resize(canvas,(2800,round(canvas.shape[0]*scale)),interpolation=cv2.INTER_AREA)
    return canvas

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('backup_dir',type=Path)
    ap.add_argument('candidate_dir',type=Path)
    ap.add_argument('audit_dir',type=Path)
    ap.add_argument('output_dir',type=Path)
    ap.add_argument('--top',type=int,default=30)
    ap.add_argument('--per-document',type=int,default=3)
    a=ap.parse_args()
    if a.top<1 or a.per_document<1:ap.error('positive limits required')
    csvpath=a.audit_dir/'line_quality.csv'
    if not csvpath.is_file():ap.error(f'Missing line-level audit: {csvpath}')
    with csvpath.open(newline='',encoding='utf8') as f:rows=list(csv.DictReader(f))
    for r in rows:r['risk_score']=round(float(score(r)),4)
    rows.sort(key=lambda x:x['risk_score'],reverse=True)
    manifest=a.candidate_dir/'pages.jsonl'
    entries={}
    with manifest.open(encoding='utf8') as f:
        for line in f:
            try:
                r=json.loads(line)
                if r.get('status')=='candidate_saved':
                    entries[r['source_archive'],r['member']]=r
            except (KeyError,ValueError):continue
    selected=[];counts=Counter();pages=set()
    for r in rows:
        doc=r['source_archive']
        if counts[doc]>=a.per_document:continue
        key=doc,r['member']
        if key not in entries:continue
        selected.append(r);counts[doc]+=1;pages.add(key)
        if len(selected)>=a.top:break
    a.output_dir.mkdir(parents=True,exist_ok=True)
    viz=a.output_dir/'side_by_side';viz.mkdir(exist_ok=True)
    successes=[];errors=[];archives={}
    try:
        for rank,r in enumerate(selected,1):
            key=r['source_archive'],r['member']
            try:
                e=entries[key]
                if key[0] not in archives:
                    archives[key[0]]=zipfile.ZipFile(a.backup_dir/key[0])
                orig=read_polys(archives[key[0]].read(key[1]))
                cand=read_polys(Path(e['output']).read_bytes())
                lid=r['line_id']
                if lid not in orig or lid not in cand:raise ValueError('Line absent in source or candidate')
                im=cv2.imread(str(e['image']))
                if im is None:raise ValueError('Image cannot be opened')
                neighbors=[p for k,p in orig.items() if k!=lid]
                rect=crop_rect(orig[lid],cand[lid],im.shape)
                panel=compose(im,orig[lid],cand[lid],neighbors,rect,lid)
                if panel is None:raise ValueError('Invalid crop')
                filename=f"{rank:03d}_{Path(key[0]).stem}_{Path(key[1]).stem}_{''.join(c for c in lid if c.isalnum() or c in '-_')[:45]}.jpg"
                out=viz/filename
                if not cv2.imwrite(str(out),panel):raise OSError('Image write failed')
                successes.append(dict(rank=rank,source_archive=key[0],member=key[1],
                    line_id=lid,risk_score=r['risk_score'],area_ratio=r['area_ratio'],
                    overlap_increase_px=r['overlap_increase_px'],lost_ink_pixels=r['lost_ink_pixels'],
                    panel=str(out)))
            except Exception as exc:
                errors.append(dict(rank=rank,source_archive=key[0],member=key[1],line_id=r['line_id'],error=str(exc)))
    finally:
        for z in archives.values():z.close()
    with (a.output_dir/'review_index.csv').open('w',newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=['rank','source_archive','member','line_id','risk_score','area_ratio','overlap_increase_px','lost_ink_pixels','panel'])
        writer.writeheader();writer.writerows(successes)
    report=dict(lines_ranked=len(rows),requested=a.top,panels_written=len(successes),
                documents_covered=len(set(r['source_archive'] for r in successes)),
                failures=errors,
                note='Risk scores prioritize review, not quality judgments; same original neighbor geometry displayed in both panels.')
    (a.output_dir/'review_summary.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
