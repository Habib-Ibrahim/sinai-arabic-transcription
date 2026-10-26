#!/usr/bin/env python3
"""Ink-aware writing-area envelope, review-only.

Uses existing PAGE main-line polygons to identify probable text rows and local
image evidence to estimate natural ink extent. Never edits PAGE XML, baselines,
line polygons, or labels. Per-row evidence is aggregated across adjacent rows,
so a single isolated protrusion cannot redefine a manuscript margin.
"""
import argparse,json
from pathlib import Path
import cv2,numpy as np
from xml.etree import ElementTree as ET

def tag(e):return e.tag.rsplit('}',1)[-1]
def get_polys(path):
    root=ET.parse(path).getroot();out={}
    for line in root.iter():
        if tag(line)!='TextLine':continue
        co=next((x for x in line if tag(x)=='Coords'),None)
        if co is None or not co.get('points'):continue
        try:out[line.get('id')]=np.array([tuple(map(int,p.split(','))) for p in co.get('points').split()],np.int32)
        except ValueError:pass
    return out

def component_ink(gray):
    # Local manuscript background is heterogeneous: adaptive threshold avoids
    # assuming that red rubrication and faded black strokes share a fixed value.
    blur=cv2.GaussianBlur(gray,(3,3),0)
    binary=cv2.adaptiveThreshold(blur,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
              cv2.THRESH_BINARY_INV,51,12)
    n,labels,stats,_=cv2.connectedComponentsWithStats(binary,8)
    good=np.zeros_like(binary)
    for k in range(1,n):
        x,y,w,h,area=stats[k]
        if area>=3 and (w>=2 or h>=2) and area<=.025*binary.size:
            good[labels==k]=255
    return good

def row_ink_extent(ink,mask,poly,spacing,W,H):
    xmin=int(np.min(poly[:,0]));xmax=int(np.max(poly[:,0]))
    ymin=int(np.min(poly[:,1]));ymax=int(np.max(poly[:,1]))
    # Local search, only a fraction of row spacing on either horizontal side.
    reach=int(np.clip(.55*spacing,20,130))
    ya=max(0,ymin-int(.12*spacing));yb=min(H,ymax+int(.12*spacing)+1)
    xa=max(0,xmin-reach);xb=min(W,xmax+reach+1)
    if ya>=yb or xa>=xb:return None
    # Keep a single main-line row from absorbing ink of close neighbors.
    roi=ink[ya:yb,xa:xb]
    own=mask[ya:yb,xa:xb]
    n,lab,stats,_=cv2.connectedComponentsWithStats((roi>0).astype(np.uint8),8)
    support=[]
    # Admit components attached to or extremely close to this line's polygon.
    near=cv2.dilate(own,np.ones((7,7),np.uint8))
    for k in range(1,n):
        x,y,w,h,area=stats[k]
        if area<3:continue
        pix=lab[y:y+h,x:x+w]==k
        if not np.any(pix & (near[y:y+h,x:x+w]>0)):continue
        # An isolated dot cannot establish a new writing-area endpoint:
        # require a stroke-like component of sufficient height or ink area.
        if h<max(4,.16*spacing) and area<max(22,.025*spacing**2):continue
        support.append((xa+x,xa+x+w-1))
    if not support:return None
    return min(x[0] for x in support),max(x[1] for x in support)

def run_page(page,src,impath):
    img=cv2.imread(str(impath))
    if img is None:raise ValueError('Image unreadable')
    H,W=img.shape[:2]; gray=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)
    ink=component_ink(gray);polys=get_polys(src)
    spacing=max(10,float(page['median_line_spacing']))
    coarse_left=float(page['body_left_capacity']);coarse_right=float(page['body_right_alignment'])
    width=coarse_right-coarse_left
    evidence=[]
    for r in page['lines']:
        # Main text categories only, no marginalia. Short main-text lines
        # do not anchor the writing envelope.
        if r.get('category')!='main' or float(r['width'])<.55*width:continue
        polygon=polys.get(r['id'])
        if polygon is None or len(polygon)<3:continue
        mask=np.zeros((H,W),np.uint8);cv2.fillPoly(mask,[polygon],255)
        bounds=row_ink_extent(ink,mask,polygon,spacing,W,H)
        if bounds is None:continue
        evidence.append(dict(id=r['id'],y=float(r['bl_y']),
            ink_left=int(bounds[0]),ink_right=int(bounds[1]),
            poly_left=int(np.min(polygon[:,0])),poly_right=int(np.max(polygon[:,0]))))
    if len(evidence)<3:
        return dict(page=page['page'],status='insufficient_ink_evidence',anchors=len(evidence)),img
    evidence.sort(key=lambda x:x['y'])
    # Evidence from neighboring rows: 3 or more locally consistent anchors,
    # using an outer percentile rather than an absolute extreme.
    grid=np.array(page.get('grid_y') or [r['y'] for r in evidence],float)
    result=[]
    # A page-wide reference comes from central, long lines, never from the
    # final short/terminal line. Local deviations require corroboration.
    robust_left=float(np.median([z['ink_left'] for z in evidence]))
    robust_right=float(np.median([z['ink_right'] for z in evidence]))
    for y in grid:
        neighbors=[z for z in evidence if abs(z['y']-y)<=2.6*spacing]
        if len(neighbors)<3:
            result.append(dict(y=round(float(y),1),left=coarse_left,right=coarse_right,
                support=len(neighbors),confidence=0,reason='fixed_fallback'));continue
        ls=np.array([z['ink_left'] for z in neighbors]);rs=np.array([z['ink_right'] for z in neighbors])
        # A one-sided last/first row cannot anchor a boundary shift.
        before=sum(z['y']<y-.3*spacing for z in neighbors)
        after=sum(z['y']>y+.3*spacing for z in neighbors)
        if before<1 or after<1:
            result.append(dict(y=round(float(y),1),left=round(robust_left,1),right=round(robust_right,1),
                support=len(neighbors),confidence=0,reason='terminal_or_one_sided_fallback'))
            continue
        # Candidate margins from recurrent ink in a balanced neighborhood.
        left=float(np.quantile(ls,.30));right=float(np.quantile(rs,.70))
        # Reject extreme outliers by requiring line-to-line continuity of the
        # probable body, not by clamping back to fixed grey boundary.
        median_l=float(np.median(ls));median_r=float(np.median(rs))
        guard=max(25,.70*spacing)
        left=max(left,median_l-guard);right=min(right,median_r+guard)
        # An inward shift must be corroborated by the majority of neighboring
        # lines; a short final row cannot redefine the page's writing area.
        inward_guard=max(18,.16*spacing)
        if left>robust_left+inward_guard and np.count_nonzero(ls>robust_left+inward_guard)<4:
            left=robust_left
        if right<robust_right-inward_guard and np.count_nonzero(rs<robust_right-inward_guard)<4:
            right=robust_right
        confidence=min(1.,(len(neighbors)-2)/4)
        result.append(dict(y=round(float(y),1),left=round(left,1),right=round(right,1),
            support=len(neighbors),confidence=round(confidence,2),reason='ink_supported'))
    return dict(page=page['page'],status='review_only',anchors=len(evidence),
        fixed_left=coarse_left,fixed_right=coarse_right,rows=result,ink_evidence=evidence),img

def paint(img,fit):
    H,W=img.shape[:2]
    for key,color in [('fixed_left',(130,130,130)),('fixed_right',(130,130,130))]:
        x=int(fit[key]);cv2.line(img,(x,0),(x,H-1),color,2,cv2.LINE_AA)
    rows=fit['rows']
    if rows:
        for name,color in [('left',(0,215,240)),('right',(225,80,175))]:
            pts=np.array([[int(round(r[name])),int(round(r['y']))] for r in rows],np.int32)
            cv2.polylines(img,[pts],False,color,4,cv2.LINE_AA)
            for r in rows:
                x,y=int(round(r[name])),int(round(r['y']))
                cv2.circle(img,(x,y),4 if r['confidence'] else 2,color,-1)
    scale=min(1.,1400/W)
    if scale<1:img=cv2.resize(img,(round(W*scale),round(H*scale)),interpolation=cv2.INTER_AREA)
    return img

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('geometry_results',type=Path);ap.add_argument('staged_samples',type=Path)
    ap.add_argument('output',type=Path)
    a=ap.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    summary=[]
    for reportpath in sorted(a.geometry_results.glob('sinai_*/geometry_report.json')):
        manuscript=reportpath.parent.name
        dest=a.output/manuscript;(dest/'overlays').mkdir(parents=True,exist_ok=True)
        results=[];done=0
        for page in json.loads(reportpath.read_text(encoding='utf8'))['pages']:
            stem=page['page'];folder=a.staged_samples/manuscript
            try:
                fit,img=run_page(page,folder/(stem+'.xml'),folder/(stem+'.jpg'))
                if fit['status']=='review_only':
                    if cv2.imwrite(str(dest/'overlays'/(stem+'.jpg')),paint(img,fit)):done+=1
                results.append(fit)
            except Exception as exc:
                results.append(dict(page=stem,status='error',reason=str(exc)))
        (dest/'ink_envelope.json').write_text(json.dumps(dict(method='image_aware_body_envelope_v2_terminal_guard',
          read_only=True,pages=results),indent=2,ensure_ascii=False),encoding='utf8')
        summary.append(dict(manuscript=manuscript,pages=len(results),overlays=done,
            insufficient=sum(x['status']=='insufficient_ink_evidence' for x in results),
            errors=sum(x['status']=='error' for x in results)))
        print(summary[-1],flush=True)
    (a.output/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
    if not summary:raise SystemExit('No geometry reports found')
if __name__=='__main__':main()
