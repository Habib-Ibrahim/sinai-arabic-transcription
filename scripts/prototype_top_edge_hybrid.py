#!/usr/bin/env python3
"""Experimental, read-only top-edge hybrid masks for three PAGE XML cases.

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

def propose(image,old,new,baseline,other):
    H,W=image.shape[:2]
    original=line_mask(old,(H,W))
    proposed=line_mask(new,(H,W))
    # Only pixels newly acquired above the pre-existing mask can be trimmed.
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    # Adaptive threshold responds to aged parchment. Avoid confusing black
    # exterior with ink using a light-paper gate, computed locally per column.
    hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    bright=gray>55
    ink=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                              cv2.THRESH_BINARY_INV,31,12)>0
    ink&=bright
    # Subtract known neighboring line polygons from candidate ink support.
    occupied=np.zeros((H,W),np.uint8)
    for poly in other:cv2.fillPoly(occupied,[poly],255)
    ink[occupied>0]=False
    xs=np.where(proposed.any(axis=0))[0]
    if len(xs)<20:return new,{'status':'unchanged','reason':'candidate too short'}
    orig_top=np.full(W,H,dtype=np.int32)
    for x in np.where(original.any(axis=0))[0]:
        orig_top[x]=np.flatnonzero(original[:,x])[0]
    # Locate the candidate's most plausible ink top locally, and restrict
    # only dramatic upward expansion relative to its original upper edge.
    new_top=np.full(W,H,dtype=np.int32)
    new_bottom=np.zeros(W,dtype=np.int32)
    for x in xs:
        ys=np.flatnonzero(proposed[:,x]);new_top[x]=ys[0];new_bottom[x]=ys[-1]
    original_present=orig_top<H
    widths=np.where(original_present)[0]
    typical_orig=int(np.median(orig_top[widths])) if len(widths) else H
    # A 31px horizontal support neighborhood protects ascenders/diacritics.
    supported=np.zeros(W,dtype=np.int32)
    changes=0
    for x in xs:
        t=new_top[x]; bottom=new_bottom[x]
        if bottom<=t:continue
        ref=int(orig_top[x]) if original_present[x] else typical_orig
        if ref-t<14:continue
        lo=max(0,x-15);hi=min(W,x+16)
        local_ink=ink[t:min(bottom+1,ref+8),lo:hi]
        yy,xx=np.where(local_ink)
        if len(yy):
            # Keep high ink but reject small isolated specks.
            hist=np.bincount(yy,minlength=local_ink.shape[0])
            cumulative=np.convolve(hist,np.ones(7,dtype=int),mode='same')
            valid=np.where(cumulative>=3)[0]
            ink_top=t+int(valid[0]) if len(valid) else ref
        else:ink_top=ref
        # Leave 7px above the highest supported ink; trim only expansion
        # beyond original by >=14px, never push below original upper mask.
        clip_y=max(t,min(ref,ink_top-7))
        if clip_y>t+13:
            proposed[t:clip_y,x]=0
            changes+=clip_y-t
    contours,_=cv2.findContours(proposed,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if len(contours)!=1 or cv2.contourArea(contours[0])<20:
        return new,{'status':'unchanged','reason':'hybrid became disconnected or invalid'}
    poly=cv2.approxPolyDP(contours[0],1.25,True)[:,0,:]
    if len(poly)<3:return new,{'status':'unchanged','reason':'degenerate polygon'}
    return poly,{'status':'proposed','trimmed_pixels':int(changes),
                 'original_area_px':int(original.sum()/255),
                 'candidate_area_px':int(line_mask(new,(H,W)).sum()/255),
                 'hybrid_area_px':int(proposed.sum()/255)}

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
