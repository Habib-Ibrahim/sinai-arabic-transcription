#!/usr/bin/env python3
"""Experimental v2, read-only top-edge hybrid masks for three PAGE XML cases.

Produces ORIGINAL / KRAKEN / HYBRID triptychs. Trims upward candidate
excursions only where a horizontal column has no supported foreground ink.
Does NOT assert that Otsu foreground implies correct handwriting ownership.
Does not rewrite PAGE XML or the live database.
"""
import argparse,json,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
import cv2,numpy as np

CASES=[('document_589.zip','34r.xml'),('document_439.zip','131r.xml'),
       ('document_439.zip','86r.xml')]

def local(t):return t.rsplit('}',1)[-1]
def lines(blob):
    root=ET.fromstring(blob);out={}
    for x in root.iter():
        if local(x.tag)!='TextLine':continue
        c=next((y for y in x if local(y.tag)=='Coords'),None)
        b=next((y for y in x if local(y.tag)=='Baseline'),None)
        if c is None or not c.get('points') or not x.get('id'):continue
        try:
            pp=np.asarray([[int(float(v)) for v in pair.split(',')] for pair in c.get('points').split()],np.int32)
            bb=np.asarray([[int(float(v)) for v in pair.split(',')] for pair in b.get('points').split()],np.int32) if b is not None else np.empty((0,2),np.int32)
            if len(pp)>2:out[x.get('id')]=(pp,bb)
        except ValueError:pass
    return out

def line_mask(poly,shape):
    mask=np.zeros(shape,np.uint8);cv2.fillPoly(mask,[poly],255);return mask

def smooth_upper(values, radius=11):
    """Median regularization followed by a short triangular low-pass filter."""
    from numpy.lib.stride_tricks import sliding_window_view
    a=np.pad(np.asarray(values,dtype=np.float64),(radius,radius),mode='edge')
    med=np.median(sliding_window_view(a,2*radius+1),axis=1)
    kernel=np.arange(1,8,dtype=np.float64)
    kernel=np.r_[kernel,kernel[-2::-1]]
    kernel/=kernel.sum()
    return np.convolve(np.pad(med,(6,6),mode='edge'),kernel,mode='valid')

def propose(image,old,new,baseline,other):
    """Trim only unsupported upward space; never change the candidate bottom."""
    H,W=image.shape[:2]
    original=line_mask(old,(H,W))
    proposed=line_mask(new,(H,W))
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    ink=(cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                             cv2.THRESH_BINARY_INV,31,12)>0)&(gray>55)
    occupied=np.zeros((H,W),np.uint8)
    for poly in other:cv2.fillPoly(occupied,[poly],255)
    ink[occupied>0]=False
    xs=np.flatnonzero(proposed.any(axis=0))
    if len(xs)<20:return new,{'status':'unchanged','reason':'candidate too short'}
    xstart,xstop=int(xs[0]),int(xs[-1])
    orig_top=np.full(W,H,dtype=int)
    cand_top=np.full(W,H,dtype=int)
    cand_bottom=np.zeros(W,dtype=int)
    for x in xs:
        y=np.flatnonzero(proposed[:,x])
        cand_top[x],cand_bottom[x]=int(y[0]),int(y[-1])
        old_y=np.flatnonzero(original[:,x])
        if len(old_y):orig_top[x]=int(old_y[0])
    typical=int(np.median(orig_top[orig_top<H])) if np.any(orig_top<H) else H
    # Baseline gives an independent upper-height ceiling for top-edge lines.
    # Calculate only when the baseline is a plausible horizontal one.
    baseline_ref=None
    if len(baseline)>=2 and np.ptp(baseline[:,0])>=80:
        bx=np.asarray(baseline[:,0],float)
        by=np.asarray(baseline[:,1],float)
        order=np.argsort(bx)
        bx,by=bx[order],by[order]
        unique=np.r_[True,np.diff(bx)>0]
        if unique.sum()>1:
            baseline_ref=np.interp(xs,bx[unique],by[unique])
    heights=(cand_bottom[xs]-cand_top[xs]).astype(float)
    if baseline_ref is not None:
        heights=np.maximum(1,baseline_ref-cand_top[xs])
    line_height=float(np.median(heights))
    # Avoid a single huge Kraken expansion dictating this budget. The proposed
    # ceiling remains permissive enough for ascenders and diacritics.
    original_height=np.median([
        max(1,int(cand_bottom[x]-orig_top[x])) for x in xs if orig_top[x]<H
    ]) if np.any(orig_top[xs]<H) else line_height
    budget=max(26.,min(line_height*0.78,max(35.,original_height*2.1)))
    raw_top=cand_top[xs].astype(float).copy()
    intended=raw_top.copy()
    for i,x in enumerate(xs):
        top=int(cand_top[x]); bottom=int(cand_bottom[x])
        if bottom<=top:continue
        ref=int(orig_top[x]) if orig_top[x]<H else typical
        if ref-top<14:continue
        # Use baseline, not parchment edge, to avoid preserving huge blank sky.
        allowed=top
        if baseline_ref is not None:
            allowed=max(top,int(round(baseline_ref[i]-budget)))
        hi=min(H,max(top+1,min(bottom+1,ref+10)))
        a=max(0,x-12);b=min(W,x+13)
        support=ink[top:hi,a:b]
        hit=np.sum(support,axis=1)
        valid=np.flatnonzero(np.convolve(hit,np.ones(7),mode='same')>=4)
        ink_y=top+int(valid[0]) if len(valid) else ref
        # No trimming below old top, and no trimming into supported ink.
        intended[i]=max(top,min(ref,ink_y-8,max(allowed,top)))
    # Regularization eliminates single-pixel vertical needles; do not smooth
    # down through high ink peaks. A rolling low quantile is deliberately
    # conservative with ascenders.
    smooth=smooth_upper(intended, radius=9)
    smooth=np.minimum(smooth,np.maximum(raw_top,intended-8))
    # Clamp to already-existing candidate: only removal is allowed.
    smooth=np.maximum(raw_top,smooth)
    changes=0
    for i,x in enumerate(xs):
        target=int(round(smooth[i]))
        if target-cand_top[x]<9:continue
        # Each column keeps all candidate pixels at or below the new top.
        proposed[int(cand_top[x]):target,x]=0
        changes+=target-int(cand_top[x])
    # Small smoothing of the binary top mask prevents disconnected fine spikes.
    contours,_=cv2.findContours(proposed,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if len(contours)!=1 or cv2.contourArea(contours[0])<20:
        return new,{'status':'unchanged','reason':'hybrid disconnected'}
    poly=cv2.approxPolyDP(contours[0],2.0,True)[:,0,:]
    if len(poly)<3:return new,{'status':'unchanged','reason':'degenerate'}
    return poly,dict(status='proposed',trimmed_pixels=int(changes),
       upper_budget_px=round(budget,2),
       original_area_px=int(np.count_nonzero(original)),
       candidate_area_px=int(np.count_nonzero(line_mask(new,(H,W)))),
       hybrid_area_px=int(np.count_nonzero(proposed)))

def panel(image,poly,title,color,rect):
    x0,y0,x1,y1=rect
    crop=image[y0:y1,x0:x1].copy()
    cv2.polylines(crop,[poly-np.array([x0,y0])],True,color,3,cv2.LINE_AA)
    top=np.full((45,crop.shape[1],3),245,np.uint8)
    cv2.putText(top,title,(8,30),cv2.FONT_HERSHEY_SIMPLEX,.8,(30,30,30),2,cv2.LINE_AA)
    return np.vstack([top,crop])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('candidate_dir',type=Path)
    p.add_argument('output_dir',type=Path)
    a=p.parse_args()
    a.output_dir.mkdir(parents=True,exist_ok=True)
    entries={}
    for row in (a.candidate_dir/'pages.jsonl').read_text().splitlines():
        try:
            r=json.loads(row)
            if r.get('status')=='candidate_saved':entries[(r['source_archive'],r['member'])]=r
        except (ValueError,KeyError):continue
    report=[]
    for archive,member in CASES:
        key=(archive,member)
        if key not in entries:
            report.append(dict(archive=archive,member=member,error='candidate missing'));continue
        entry=entries[key]
        with zipfile.ZipFile(a.backup_dir/archive) as z:
            old=lines(z.read(member))
        new=lines(Path(entry['output']).read_bytes())
        if set(old)!=set(new):
            report.append(dict(archive=archive,member=member,error='line IDs differ'));continue
        im=cv2.imread(entry['image'])
        if im is None:
            report.append(dict(archive=archive,member=member,error='image missing'));continue
        # Select line(s) with the most compressed original vertical extent
        # compared with candidate; restrict to long horizontal original lines.
        eligible=[]
        for lid,(poly,b) in old.items():
            if lid not in new:continue
            pp=new[lid][0]
            ow=np.ptp(poly[:,0]);oh=np.ptp(poly[:,1]);nh=np.ptp(pp[:,1])
            if ow>160 and ow>3*max(1,oh) and nh>oh*1.5:
                eligible.append((nh/max(1,oh),lid))
        for _,lid in sorted(eligible,reverse=True)[:2]:
            o,bl=old[lid];n=new[lid][0]
            neighbors=[x[0] for k,x in old.items() if k!=lid]
            h,info=propose(im,o,n,bl,neighbors)
            allpts=np.vstack([o,n,h])
            H,W=im.shape[:2]
            rect=(max(0,int(allpts[:,0].min())-55),max(0,int(allpts[:,1].min())-50),
                  min(W,int(allpts[:,0].max())+56),min(H,int(allpts[:,1].max())+51))
            views=[panel(im,p,title,col,rect) for p,title,col in
                   [(o,'ORIGINAL (blue)',(255,0,0)),(n,'KRAKEN (orange)',(0,165,255)),
                    (h,'HYBRID (green)',(0,180,0))]]
            width=min(v.shape[1] for v in views)
            canvas=np.hstack([v[:,:width] for v in views])
            if canvas.shape[1]>3300:
                q=3300/canvas.shape[1]
                canvas=cv2.resize(canvas,(3300,max(1,round(canvas.shape[0]*q))))
            outfile=a.output_dir/f"{Path(archive).stem}_{Path(member).stem}_{lid[:16]}.jpg"
            cv2.imwrite(str(outfile),canvas)
            report.append(dict(archive=archive,member=member,line_id=lid,
                               comparison=str(outfile),**info))
    (a.output_dir/'summary.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
