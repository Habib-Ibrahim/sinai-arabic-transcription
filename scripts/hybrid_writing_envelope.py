#!/usr/bin/env python3
"""Hybrid writing-envelope reviewer: stable manuscript margins + sustained drift.

No editing of PAGE XML, line labels, masks, or baselines. A writing envelope is
not a letter-clipping polygon. Local shifts require >=3 successive body rows
with high-confidence, substantial-length aligned text; isolated short lines
cannot pull the boundary inward. Ambiguous pages fall back to fixed margins.
"""
import argparse,json,math
from pathlib import Path
import cv2
import numpy as np

def robust_scale(v):
    a=np.asarray(v,float)
    return float(1.4826*np.median(np.abs(a-np.median(a)))) if len(a) else 0.

def build(page, window=2, min_support=3, max_shift_fraction=.12):
    lines=page['lines']; spacing=max(1.,float(page['median_line_spacing']))
    original_left=float(page['body_left_capacity'])
    original_right=float(page['body_right_alignment'])
    capacity=max(1.,original_right-original_left)
    grid=np.array(page.get('grid_y',[]),float)
    if not len(grid):
        grid=np.array(sorted({float(r['bl_y']) for r in lines if r.get('category')=='main'}),float)
    if not len(grid):
        return dict(page=page['page'],status='no_grid',lines=[])
    # Select robust, long, normally aligned main-body lines. Require >=80%
    # body width so a shortened line ending cannot move the local envelope.
    anchor=[]
    for r in lines:
        if r.get('category')!='main' or float(r.get('width',0))<.80*capacity:continue
        y=float(r['bl_y']);i=int(np.argmin(np.abs(grid-y)))
        if abs(y-grid[i])>.33*spacing:continue
        anchor.append((i,y,float(r['xmin']),float(r['xmax']),r['id']))
    anchor_by_row={}
    for item in anchor:
        anchor_by_row.setdefault(item[0],[]).append(item)
    # At each row retain the widest coherent main-text segment, not fragments.
    anchors={i:max(vals,key=lambda v:v[3]-v[2]) for i,vals in anchor_by_row.items()}
    # Global anchor references are robust against a few outlier short lines.
    global_left=float(np.median([v[2] for v in anchors.values()])) if anchors else original_left
    global_right=float(np.median([v[3] for v in anchors.values()])) if anchors else original_right
    tolerance=max(18.,.14*spacing)
    qleft=[];qright=[];conf=[];reasons=[];n_support=[]
    for i,y in enumerate(grid):
        nearby=sorted(j for j in anchors if abs(j-i)<=window)
        # Only genuinely consecutive anchored rows demonstrate sustained drift.
        groups=[];current=[]
        for j in nearby:
            if current and j!=current[-1]+1:groups.append(current);current=[]
            current.append(j)
        if current:groups.append(current)
        run=max(groups,key=len,default=[])
        candidate=run if len(run)>=min_support and i>=run[0] and i<=run[-1] else []
        n_support.append(len(candidate))
        if not candidate:
            qleft.append(original_left);qright.append(original_right)
            conf.append(0.);reasons.append('fixed_fallback_insufficient_consecutive_support')
            continue
        ls=np.array([anchors[j][2] for j in candidate]);rs=np.array([anchors[j][3] for j in candidate])
        # Exclude outliers even inside a consecutive run.
        ml=float(np.median(ls));mr=float(np.median(rs))
        keep=(np.abs(ls-ml)<=max(tolerance,2*robust_scale(ls))) & (np.abs(rs-mr)<=max(tolerance,2*robust_scale(rs)))
        if int(keep.sum())<min_support:
            qleft.append(original_left);qright.append(original_right)
            conf.append(0.);reasons.append('fixed_fallback_endpoint_disagreement')
            continue
        ls=ls[keep];rs=rs[keep]
        # Smooth position is median, not polygon extremity; cap drift relative
        # to established robust BODY margins (not individual text endpoint).
        proposed_left=float(np.median(ls))
        proposed_right=float(np.median(rs))
        cap=max(12.,max_shift_fraction*spacing)
        # Differences larger than the cap are ambiguous changes in layout.
        left_offset=float(np.clip(proposed_left-original_left,-cap,cap))
        right_offset=float(np.clip(proposed_right-original_right,-cap,cap))
        confidence=min(1.,len(ls)/(min_support+2))
        qleft.append(original_left+left_offset*confidence)
        qright.append(original_right+right_offset*confidence)
        conf.append(round(confidence,3))
        clipped=(abs(proposed_left-original_left)>cap or abs(proposed_right-original_right)>cap)
        reasons.append('sustained_shift_capped_review' if clipped else 'sustained_shift')
    # Row-to-row slope constraint blocks accidental zigzags. If clipping the
    # difference would change the boundary, flag review, but retain the
    # original robust fixed margin for that row rather than fabricating a path.
    max_delta=max(8.,.055*spacing)
    for side in (qleft,qright):
        for i in range(1,len(side)):
            if abs(side[i]-side[i-1])>max_delta:
                side[i]=float(np.clip(side[i],side[i-1]-max_delta,side[i-1]+max_delta))
                reasons[i]+=';rate_limited'
    notes=[]
    for r in lines:
        y=float(r['bl_y']);i=int(np.argmin(np.abs(grid-y)))
        label=r.get('category','unknown')
        flags=[]
        if label in ('main_short','main_fragment'):flags.append('possible_normal_short_or_split_body_line')
        if label in ('marginalia_protected','interlinear_protected','protected_review','small_on_grid_review'):
            flags.append('nonbody_label_not_verified')
        notes.append(dict(id=r['id'],first_pass_category=label,row_index=i,
                          boundary_confidence=conf[i],flags=flags))
    return dict(page=page['page'],status='review_only',fixed_left=original_left,
      fixed_right=original_right,global_anchor_medians=[global_left,global_right],
      grid_y=[round(float(z),2) for z in grid],
      hybrid_left=[round(z,1) for z in qleft],hybrid_right=[round(z,1) for z in qright],
      confidence=conf,consecutive_support=n_support,reason=reasons,
      anchors=len(anchors),line_reviews=notes)

def draw(imgpath,report,path):
    im=cv2.imread(str(imgpath))
    if im is None:return False
    h,w=im.shape[:2]
    for side in ('left','right'):
        x=int(round(report['fixed_'+side]))
        cv2.line(im,(x,0),(x,h-1),(130,130,130),2,cv2.LINE_AA)
    ys=report['grid_y']
    for side,col in [('left',(0,190,230)),('right',(210,75,175))]:
        xs=report['hybrid_'+side]
        for i in range(1,len(ys)):
            if ys[i]<=ys[i-1]:continue
            a=(int(round(xs[i-1])),int(round(ys[i-1])))
            b=(int(round(xs[i])),int(round(ys[i])))
            confident=min(report['confidence'][i-1],report['confidence'][i])>0
            # solid = supported drift; dotted-like thin = fixed fallback
            cv2.line(im,a,b,col,4 if confident else 1,cv2.LINE_AA)
        for x,y,c in zip(xs,ys,report['confidence']):
            cv2.circle(im,(int(round(x)),int(round(y))),4 if c else 2,col,-1,cv2.LINE_AA)
    scale=min(1.,1400/w)
    if scale<1:im=cv2.resize(im,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_AREA)
    return bool(cv2.imwrite(str(path),im))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('geometry_results',type=Path)
    p.add_argument('staged_samples',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--window-rows',type=int,default=2)
    p.add_argument('--min-support',type=int,default=3)
    p.add_argument('--max-shift-fraction',type=float,default=.12)
    a=p.parse_args()
    if a.window_rows<1 or a.min_support<2 or not 0<a.max_shift_fraction<=.3:
        p.error('Invalid model settings')
    a.output.mkdir(parents=True,exist_ok=True)
    summary=[]
    for infile in sorted(a.geometry_results.glob('sinai_*/geometry_report.json')):
        name=infile.parent.name;target=a.output/name
        (target/'overlays').mkdir(parents=True,exist_ok=True)
        pages=[]
        for original in json.loads(infile.read_text())['pages']:
            r=build(original,a.window_rows,a.min_support,a.max_shift_fraction)
            if r['status']=='review_only':
                r['overlay_written']=draw(a.staged_samples/name/(r['page']+'.jpg'),r,target/'overlays'/(r['page']+'.jpg'))
            pages.append(r)
        (target/'hybrid_margins.json').write_text(json.dumps(dict(
          method='hybrid_stable_body_with_sustained_local_drift_v1',
          original_xml_modified=False,
          warning='Geometric description only, not clipping, relabeling, or marginalia detection.',
          pages=pages),indent=2),encoding='utf8')
        summary.append(dict(manuscript=name,pages=len(pages),
            fitted=sum(p['status']=='review_only' for p in pages),
            overlays=sum(bool(p.get('overlay_written')) for p in pages),
            supported_rows=sum(sum(c>0 for c in p.get('confidence',[])) for p in pages),
            fallback_rows=sum(sum(c==0 for c in p.get('confidence',[])) for p in pages)))
    (a.output/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
    if not summary:raise SystemExit('No input geometry_report.json found')
if __name__=='__main__':main()
