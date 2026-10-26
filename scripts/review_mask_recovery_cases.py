#!/usr/bin/env python3
"""Find collapsed/undersized original line masks with plausible Kraken recovery.

Reuses the existing quality CSV and PAGE XML, no recalculation or DB writes.
Ranking is review-only: recovered ink alone is not evidence of correct ownership.
"""
import argparse,csv,json,zipfile
from collections import Counter
from pathlib import Path
import cv2,numpy as np
from review_mask_quality_cases import read_polys,crop_rect,compose

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('candidate_dir',type=Path)
    p.add_argument('audit_dir',type=Path)
    p.add_argument('output_dir',type=Path)
    p.add_argument('--top',type=int,default=40)
    p.add_argument('--per-document',type=int,default=5)
    a=p.parse_args()
    with (a.audit_dir/'line_quality.csv').open(newline='',encoding='utf8') as f: rows=list(csv.DictReader(f))
    entries={}
    with (a.candidate_dir/'pages.jsonl').open(encoding='utf8') as f:
        for line in f:
            try:
                r=json.loads(line)
                if r.get('status')=='candidate_saved':entries[(r['source_archive'],r['member'])]=r
            except (ValueError,KeyError):continue
    # First pass: compelling area recovery + net ink, penalize encroachment.
    candidates=[]
    for r in rows:
        try:
            area=float(r['area_ratio']);gain=int(r['added_ink_pixels'])-int(r['lost_ink_pixels'])
            added=int(r['added_ink_pixels']); lost=int(r['lost_ink_pixels'])
            overlap=max(0,int(r['overlap_increase_px']))
            oldarea=max(1,int(r['area_original']))
            newarea=max(1,int(r['area_candidate']))
        except (KeyError,ValueError):continue
        if area<1.65 or gain<150 or added<250:continue
        # Ranking supports severe recoveries, discourages neighbor incursions.
        score=(min(area,8)*10 + min(gain/oldarea,2)*45
               + min(added/newarea,1)*15
               - min(lost/oldarea,1)*30
               - min(overlap/newarea,1)*55)
        candidates.append((score,r))
    candidates.sort(key=lambda x:x[0],reverse=True)
    a.output_dir.mkdir(parents=True,exist_ok=True)
    out=a.output_dir/'side_by_side';out.mkdir(exist_ok=True)
    chosen=[];counts=Counter();seen=set();shape_rejections=Counter();archives={};geometry_cache={}
    for score,r in candidates:
        doc=r['source_archive'];page=(doc,r['member'])
        if counts[doc]>=a.per_document or page not in entries:continue
        # Allow at most two cases from one page to ensure diversity.
        if sum(1 for item in chosen if (item[1]['source_archive'],item[1]['member'])==page)>=2:continue
        # Fail closed on fragment/vertical and page-edge artifacts: this track
        # is specifically for long horizontal *text-line* mask recovery.
        try:
            if doc not in archives:archives[doc]=zipfile.ZipFile(a.backup_dir/doc)
            if page not in geometry_cache:
                geometry_cache[page]=(
                    read_polys(archives[doc].read(page[1])),
                    read_polys(Path(entries[page]['output']).read_bytes()))
            original,candidate=geometry_cache[page]
            lid=r['line_id']
            if lid not in original or lid not in candidate:raise ValueError('Missing line ID')
            old=original[lid];new=candidate[lid]
            ow=int(np.ptp(old[:,0]));oh=int(np.ptp(old[:,1]))
            nw=int(np.ptp(new[:,0]));nh=int(np.ptp(new[:,1]))
            if ow<160 or nw<160 or ow<3*max(1,oh) or nw<3*max(1,nh):
                shape_rejections['fragment_or_nonhorizontal']+=1;continue
            if nw>ow*1.5 or nh>oh*5:
                shape_rejections['disproportionate_expansion']+=1;continue
            # Use real image dimensions; do not reward recovery into page edges.
            from PIL import Image
            with Image.open(entries[page]['image']) as img:
                W,H=img.size
            if min(old[:,0].min(),new[:,0].min())<W*.025 or max(old[:,0].max(),new[:,0].max())>W*.975 or min(old[:,1].min(),new[:,1].min())<H*.025 or max(old[:,1].max(),new[:,1].max())>H*.975:
                shape_rejections['near_image_edge']+=1;continue
        except Exception:
            shape_rejections['geometry_unavailable']+=1;continue
        chosen.append((score,r));counts[doc]+=1
        if len(chosen)>=a.top:break
    review=[];errors=[]
    try:
        for rank,(score,r) in enumerate(chosen,1):
            key=(r['source_archive'],r['member'])
            try:
                e=entries[key]
                if key[0] not in archives:archives[key[0]]=zipfile.ZipFile(a.backup_dir/key[0])
                orig=read_polys(archives[key[0]].read(key[1]))
                cand=read_polys(Path(e['output']).read_bytes())
                lid=r['line_id']
                if lid not in orig or lid not in cand:raise ValueError('Line ID missing')
                im=cv2.imread(e['image'])
                if im is None:raise ValueError('Image unavailable')
                neighbors=[v for k,v in orig.items() if k!=lid]
                panel=compose(im,orig[lid],cand[lid],neighbors,
                              crop_rect(orig[lid],cand[lid],im.shape),lid)
                if panel is None:raise ValueError('Invalid crop')
                filename=f'{rank:03d}_{Path(key[0]).stem}_{Path(key[1]).stem}_{lid[:10]}.jpg'
                target=out/filename
                if not cv2.imwrite(str(target),panel):raise ValueError('Image write failed')
                review.append(dict(rank=rank,document=key[0],page=key[1],line_id=lid,
                    recovery_score=round(float(score),3),area_ratio=r['area_ratio'],
                    added_ink=r['added_ink_pixels'],lost_ink=r['lost_ink_pixels'],
                    overlap_increase=r['overlap_increase_px'],image=str(target)))
            except Exception as exc:errors.append(dict(document=key[0],page=key[1],line_id=r['line_id'],error=str(exc)))
    finally:
        for z in archives.values():z.close()
    if review:
        with (a.output_dir/'review_index.csv').open('w',newline='',encoding='utf8') as f:
            w=csv.DictWriter(f,fieldnames=list(review[0]));w.writeheader();w.writerows(review)
    summary=dict(eligible_lines=len(candidates),geometry_rejections=dict(shape_rejections),review_images=len(review),
                 documents=len({r['document'] for r in review}),errors=errors,
                 caveat='Heuristic prioritization only; human visual confirmation required.')
    (a.output_dir/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
