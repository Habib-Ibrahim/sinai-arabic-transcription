#!/usr/bin/env python3
"""Adaptive writing-envelope review for unruled Arabic manuscript pages.

Inputs: per-manuscript geometry_report.json from the original first pass and
matching staged images. Output: non-destructive JSON and image overlays.
This is a boundary MODEL, not a polygon editor or marginalia detector.
Only high-confidence wide main lines anchor the envelope. Short lines,
possible fragments and possible marginalia are never silently relabeled.
"""
import argparse,json,math
from pathlib import Path
import cv2,numpy as np

def weighted_median(values,weights):
    order=np.argsort(values);v=np.asarray(values)[order];w=np.asarray(weights)[order]
    return float(v[np.searchsorted(np.cumsum(w),np.sum(w)*.5)])

def smooth_edge(ys,xs,weights,query,spacing,window):
    out=[];confidence=[]
    ys=np.array(ys,float);xs=np.array(xs,float);weights=np.array(weights,float)
    for y in query:
        d=np.abs(ys-y)/max(spacing,1)
        mask=d<=window
        if mask.sum()<2:
            # Avoid extrapolating local scribal behavior from a single line.
            out.append(float('nan'));confidence.append(0);continue
        ww=weights[mask]*np.exp(-0.5*(d[mask]/max(.7,window/2))**2)
        center=weighted_median(xs[mask],ww)
        spread=weighted_median(np.abs(xs[mask]-center),ww)
        # Robust local fit follows gradual drift, not isolated short fragments.
        keep=np.abs(xs[mask]-center)<=max(25,3*spread)
        if keep.sum()>=2:
            xx=xs[mask][keep]; yy=ys[mask][keep]; ww=ww[keep]
            yd=(yy-y)/max(spacing,1)
            A=np.column_stack([np.ones_like(yd),yd])
            coeff=np.linalg.lstsq(A*np.sqrt(ww[:,None]),xx*np.sqrt(ww),rcond=None)[0]
            estimate=float(coeff[0])
            estimate=float(np.clip(estimate,center-max(25,2*spread),center+max(25,2*spread)))
        else:estimate=center
        out.append(estimate);confidence.append(int(mask.sum()))
    return out,confidence

def model(page,window=2.5):
    rows=page['lines'];W=float(page['width'])
    spacing=max(1,float(page['median_line_spacing']))
    # Main lines are high-confidence, but the first-pass categories are only
    # hypotheses. Restrict to wide lines to avoid short-line left endpoints.
    main=[r for r in rows if r.get('category')=='main' and
          float(r.get('width',0))>=.30*W and r.get('grid_index',-1)>=0]
    if len(main)<4:
        return dict(page=page['page'],status='insufficient_anchors',anchors=len(main),
                    left=None,right=None,lines=[])
    ys=[float(r['bl_y']) for r in main]; left=[float(r['xmin']) for r in main]
    right=[float(r['xmax']) for r in main]
    weights=[min(2.0,max(.5,float(r['width'])/(.5*W))) for r in main]
    queries=[float(y) for y in page.get('grid_y',[])]
    if not queries:queries=sorted(set(ys))
    lx,lc=smooth_edge(ys,left,weights,queries,spacing,window)
    rx,rc=smooth_edge(ys,right,weights,queries,spacing,window)
    # Fall back to original coarse limits outside supported neighborhoods.
    lx=[float(page['body_left_capacity']) if not math.isfinite(x) else x for x in lx]
    rx=[float(page['body_right_alignment']) if not math.isfinite(x) else x for x in rx]
    margin=max(12,.12*spacing)
    diagnostics=[]
    for r in rows:
        y=float(r['bl_y']); k=int(np.argmin(np.abs(np.array(queries)-y)))
        l,rgt=lx[k],rx[k]
        x0=float(r['xmin']);x1=float(r['xmax'])
        overlap=max(0,min(x1,rgt+margin)-max(x0,l-margin))/max(1,x1-x0)
        cat=r.get('category','unknown')
        # A short polygon outside an average boundary is not evidence of
        # marginalia. Only mark review candidates, never make edits.
        flags=[]
        if cat in ('marginalia_protected','interlinear_protected','protected_review','small_on_grid_review'):
            flags.append('first_pass_label_unverified')
        if cat in ('main_fragment','main_short') and abs(y-queries[k])<.32*spacing:
            flags.append('same_row_fragment_review')
        if overlap<.25 and cat not in ('main','main_short'):
            flags.append('outside_local_envelope_review')
        diagnostics.append(dict(id=r['id'],category=cat,row_index=k,
            local_left=round(l,1),local_right=round(rgt,1),
            fractional_overlap=round(overlap,3),flags=flags))
    return dict(page=page['page'],status='review_only',anchors=len(main),
                median_spacing=spacing,left=[round(x,1) for x in lx],
                right=[round(x,1) for x in rx],grid_y=queries,
                support_counts=[min(a,b) for a,b in zip(lc,rc)],
                lines=diagnostics)

def overlay(image,original,fit,path):
    im=cv2.imread(str(image))
    if im is None:return False
    H,W=im.shape[:2];q=fit.get('grid_y',[])
    if q:
        y=np.array(q,float)
        for side,color in [('left',(0,190,230)),('right',(200,50,180))]:
            values=np.array(fit[side],float)
            # Curve interpolates only between observed rows. This is a review
            # visualization, NOT a hard clipping boundary.
            samples=np.linspace(min(y),max(y),max(2,int((max(y)-min(y))/8)))
            xx=np.interp(samples,y,values)
            pts=np.column_stack([np.clip(xx,0,W-1),np.clip(samples,0,H-1)]).astype('int32')
            cv2.polylines(im,[pts],False,color,3,cv2.LINE_AA)
    for x in [original['body_left_capacity'],original['body_right_alignment']]:
        cv2.line(im,(int(x),0),(int(x),H-1),(140,140,140),2,cv2.LINE_AA)
    scale=min(1,1400/W)
    if scale<1:im=cv2.resize(im,(round(W*scale),round(H*scale)),interpolation=cv2.INTER_AREA)
    return bool(cv2.imwrite(str(path),im))

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('geometry_results',type=Path)
    a.add_argument('staged_samples',type=Path)
    a.add_argument('output',type=Path)
    a.add_argument('--window-rows',type=float,default=2.5)
    args=a.parse_args()
    if args.window_rows<1:a.error('--window-rows must be >= 1')
    args.output.mkdir(parents=True,exist_ok=True)
    allreports=[]
    for source in sorted(args.geometry_results.glob('sinai_*/geometry_report.json')):
        manuscript=source.parent.name
        records=json.loads(source.read_text(encoding='utf8'))['pages']
        dest=args.output/manuscript
        dest.mkdir(parents=True,exist_ok=True)
        (dest/'overlays').mkdir(exist_ok=True)
        summary=[]
        for page in records:
            fit=model(page,args.window_rows)
            if fit['status']=='review_only':
                image=args.staged_samples/manuscript/(page['page']+'.jpg')
                fit['overlay_written']=overlay(image,page,fit,dest/'overlays'/(page['page']+'.jpg'))
            summary.append(fit)
        (dest/'adaptive_margins.json').write_text(json.dumps({
           'method':'local-robust-line-endpoint-envelope-v1',
           'status':'review_only','original_xml_modified':False,
           'warnings':['No marginalia detection or relabeling performed.',
                       'No polygon or baseline edits. No assumption of ruled margins.',
                       'Low confidence or atypical page layouts require review.'],
           'pages':summary},indent=2,ensure_ascii=False),encoding='utf8')
        allreports.append(dict(manuscript=manuscript,pages=len(summary),
            fitted=sum(x['status']=='review_only' for x in summary),
            overlays=sum(x.get('overlay_written',False) for x in summary)))
        print(manuscript,allreports[-1],flush=True)
    (args.output/'summary.json').write_text(json.dumps(allreports,indent=2),encoding='utf8')
    if not allreports:raise SystemExit('No geometry reports found')
if __name__=='__main__':main()
