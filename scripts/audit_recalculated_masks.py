#!/usr/bin/env python3
"""Read-only QA for Project 6 original vs recalculated PAGE XML masks.

Reads frozen ZIPs and generated candidate XML; images are taken ONLY from
successful manifest entries. Works while the generator runs: considers entries
that already have a complete output file. Uses cropped raster polygon masks to
avoid full-page-per-line memory use. Ink is estimated by local Otsu threshold;
this is a diagnostic, not a ground-truth claim. Does not modify source files.
"""
import argparse,csv,json,zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
import cv2,numpy as np

def lt(e):
    tag=e if isinstance(e,str) else e.tag
    return tag.rsplit('}',1)[-1]
def polygons(blob):
    root=ET.fromstring(blob);res={}
    for el in root.iter():
        if lt(el.tag)!='TextLine':continue
        co=next((e for e in el if lt(e.tag)=='Coords'),None)
        if co is None or not co.get('points'):continue
        try:
            pts=np.array([tuple(map(int,p.split(','))) for p in co.get('points').split()],np.int32)
            if len(pts)>=3:res[el.get('id')]=pts
        except (TypeError,ValueError):pass
    return res

def mask(poly,rect):
    x0,y0,x1,y1=rect
    m=np.zeros((y1-y0,x1-x0),np.uint8)
    if len(poly)>=3:cv2.fillPoly(m,[poly-np.array([x0,y0])],1)
    return m.astype(bool)

def compare(old,new,gray,neighbor_boxes):
    H,W=gray.shape
    xmin=max(0,int(min(old[:,0].min(),new[:,0].min()))-12)
    ymin=max(0,int(min(old[:,1].min(),new[:,1].min()))-12)
    xmax=min(W,int(max(old[:,0].max(),new[:,0].max()))+14)
    ymax=min(H,int(max(old[:,1].max(),new[:,1].max()))+14)
    if xmax<=xmin or ymax<=ymin:return None
    if (xmax-xmin)*(ymax-ymin)>40_000_000:return None
    rect=xmin,ymin,xmax,ymax
    a=mask(old,rect);b=mask(new,rect)
    original=int(a.sum());recalc=int(b.sum())
    if original==0 or recalc==0:return None
    added=b&~a;removed=a&~b
    crop=gray[ymin:ymax,xmin:xmax]
    _,ink=cv2.threshold(crop,0,255,cv2.THRESH_BINARY_INV|cv2.THRESH_OTSU)
    ink=ink>0
    # Count only new ink pixels and lost ink pixels, never automatically accept.
    new_ink=int(np.count_nonzero(added&ink))
    lost_ink=int(np.count_nonzero(removed&ink))
    # Neighbor polygons assessed independently, with the SAME original neighbor
    # boundaries for both states. This is a diagnostic of encroachment, not proof
    # of wrong line ownership.
    occupied=np.zeros(a.shape,np.uint8)
    for nb in neighbor_boxes:
        bx0,by0,bx1,by1=nb[1]
        if bx1<xmin or bx0>xmax or by1<ymin or by0>ymax:continue
        cv2.fillPoly(occupied,[nb[0]-np.array([xmin,ymin])],1)
    overlaps_before=int((a&(occupied>0)).sum())
    overlaps_after=int((b&(occupied>0)).sum())
    union=int((a|b).sum());inter=int((a&b).sum())
    return dict(area_original=original,area_candidate=recalc,
                area_ratio=round(recalc/original,4),
                iou=round(inter/union,5) if union else None,
                added_pixels=int(added.sum()),removed_pixels=int(removed.sum()),
                added_ink_pixels=new_ink,lost_ink_pixels=lost_ink,
                ink_net_gain=new_ink-lost_ink,
                overlap_original_px=overlaps_before,overlap_candidate_px=overlaps_after,
                overlap_increase_px=overlaps_after-overlaps_before)

def render(img,old,new,rows,dest):
    canvas=img.copy()
    for poly in old.values():cv2.polylines(canvas,[poly],True,(255,0,0),2,cv2.LINE_AA)
    for poly in new.values():cv2.polylines(canvas,[poly],True,(0,145,255),2,cv2.LINE_AA)
    worst={r['line_id'] for r in sorted(rows,key=lambda r:
       (max(r['area_ratio'],1/max(.0001,r['area_ratio'])),abs(r['ink_net_gain'])),reverse=True)[:5]}
    for key in worst:
        if key in new:cv2.polylines(canvas,[new[key]],True,(0,0,255),4,cv2.LINE_AA)
    height,width=canvas.shape[:2];factor=min(1,1500/max(width,1))
    if factor<1:canvas=cv2.resize(canvas,(round(width*factor),round(height*factor)),interpolation=cv2.INTER_AREA)
    return bool(cv2.imwrite(str(dest),canvas,[cv2.IMWRITE_JPEG_QUALITY,88]))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('candidates_dir',type=Path)
    p.add_argument('output_dir',type=Path)
    p.add_argument('--max-pages',type=int,default=1000)
    p.add_argument('--overlays',type=int,default=30)
    a=p.parse_args()
    a.output_dir.mkdir(parents=True,exist_ok=True)
    (a.output_dir/'overlays').mkdir(exist_ok=True)
    manifest=a.candidates_dir/'pages.jsonl'
    if not manifest.is_file():p.error('Candidate pages.jsonl missing')
    # Last successful manifest record wins; do not trust partial records.
    entries={}
    for line in manifest.read_text(encoding='utf8').splitlines():
        try:
            v=json.loads(line)
            if v.get('status')=='candidate_saved':
                key=(v['source_archive'],v['member'])
                if Path(v['output']).is_file():entries[key]=v
        except (json.JSONDecodeError,KeyError):continue
    candidates=list(entries.values())[:a.max_pages]
    records=[];pages=[];failed=[];opened={}
    try:
        for entry in candidates:
            key=entry['source_archive'],entry['member']
            try:
                archive=a.backup_dir/entry['source_archive']
                if entry['source_archive'] not in opened:
                    opened[entry['source_archive']]=zipfile.ZipFile(archive)
                source=opened[entry['source_archive']].read(entry['member'])
                candidate=Path(entry['output']).read_bytes()
                old=polygons(source);new=polygons(candidate)
                if set(old)!=set(new):raise ValueError('Line IDs changed; fail closed')
                im=cv2.imread(entry['image'])
                if im is None:raise ValueError('Image unavailable')
                gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
                bounding={key:(int(poly[:,0].min()),int(poly[:,1].min()),int(poly[:,0].max()),int(poly[:,1].max())) for key,poly in old.items()}
                page_rows=[]
                for lid,orig in old.items():
                    other=[(poly,bounding[oid]) for oid,poly in old.items() if oid!=lid]
                    result=compare(orig,new[lid],gray,other)
                    if result is None:continue
                    rec=dict(source_archive=key[0],member=key[1],line_id=lid,**result)
                    records.append(rec);page_rows.append(rec)
                pages.append(dict(source_archive=key[0],member=key[1],lines=len(page_rows),
                    lines_failed_in_generator=entry.get('lines_failed',0)))
                if len(pages)<=a.overlays:
                    out=a.output_dir/'overlays'/(Path(key[0]).stem+'__'+Path(key[1]).stem+'.jpg')
                    render(im,old,new,page_rows,out)
                if len(pages)%20==0:print(f'Audited {len(pages)} pages',flush=True)
            except Exception as e:
                failed.append(dict(source_archive=key[0],member=key[1],error=str(e)))
    finally:
        for z in opened.values():z.close()
    if records:
        with (a.output_dir/'line_quality.csv').open('w',encoding='utf8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
    with (a.output_dir/'page_quality.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['source_archive','member','lines','lines_failed_in_generator'])
        w.writeheader();w.writerows(pages)
    ratios=[r['area_ratio'] for r in records]
    summary=dict(pages_audited=len(pages),lines_audited=len(records),page_failures=failed,
      lines_growing_over_50pct=sum(r['area_ratio']>1.5 for r in records),
      lines_shrinking_over_25pct=sum(r['area_ratio']<.75 for r in records),
      lines_losing_ink=sum(r['lost_ink_pixels']>0 for r in records),
      lines_with_more_neighbor_overlap=sum(r['overlap_increase_px']>0 for r in records),
      total_added_ink_pixels=sum(r['added_ink_pixels'] for r in records),
      total_lost_ink_pixels=sum(r['lost_ink_pixels'] for r in records),
      median_area_ratio=round(float(np.median(ratios)),4) if ratios else None,
      note='Ink threshold is local Otsu heuristic; margin/marginalia ownership unverified. Review before acceptance.')
    (a.output_dir/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
