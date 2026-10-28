#!/usr/bin/env python3
"""Read-only discovery of likely rubricated titles in frozen Project 6 PAGE XML.

Screen by red-ink concentration within the writing area, group adjacent red
lines, and produce a ranked review CSV with page/image and region context.
This is candidate discovery, NOT semantic title classification.
Uses images ONLY in media/documents/<document-id>/ and refuses ambiguity.
"""
import argparse,csv,json,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
import cv2,numpy as np

FIELDS=['document_id','source_archive','member','image','score','red_pixels','red_fraction',
        'red_line_bands','centered_red_bands','red_bbox','existing_region_types',
        'proposed_region_type','decision','review_notes']
def local(t):return t.rsplit('}',1)[-1]
def image_for(root,did,member,size):
    folder=root/'documents'/str(did)
    if not folder.is_dir():return None
    choices=[]
    for ext in ('.jpg','.jpeg','.png','.tif','.tiff','.webp'):
        choices.extend(p for p in folder.glob('*') if p.is_file() and p.stem.casefold()==Path(member).stem.casefold() and p.suffix.lower()==ext)
    valid=[]
    for p in choices:
        try:
            im=cv2.imread(str(p),cv2.IMREAD_REDUCED_COLOR_4)
            if im is None:continue
            # Full image dimensions checked using Pillow header only.
            from PIL import Image
            with Image.open(p) as hdr:
                if hdr.size==size:valid.append(p)
        except Exception:continue
    return valid[0] if len(valid)==1 else None

def detect(image, xml, min_red):
    H,W=image.shape[:2]
    hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    # Conservative saturation/red hue threshold. Does not equate red with title.
    red=((hsv[:,:,0]<=12)|(hsv[:,:,0]>=172))&(hsv[:,:,1]>=70)&(hsv[:,:,2]>=45)
    # Avoid border/bleed: only score central 84% width and 90% height.
    x0,x1=int(W*.08),int(W*.92);y0,y1=int(H*.05),int(H*.95)
    roi=np.zeros((H,W),bool);roi[y0:y1,x0:x1]=True
    red&=roi
    count=int(red.sum())
    if count<min_red:return None
    horizontal=red.sum(axis=1)
    # Regularize red rows to capture multiple characters in a ruby line.
    smooth=np.convolve(horizontal,np.ones(max(5,round(H*.008)))/max(5,round(H*.008)),mode='same')
    active=smooth>max(3,W*.0015)
    yy=np.flatnonzero(active)
    bands=[]
    if len(yy):
        splits=np.split(yy,np.where(np.diff(yy)>max(6,int(H*.015)))[0]+1)
        for group in splits:
            if len(group)==0:continue
            a,b=max(0,int(group.min())-5),min(H,int(group.max())+6)
            pixels=int(red[a:b,:].sum())
            if pixels<max(50,min_red//4):continue
            xx=np.flatnonzero(red[a:b,:].any(axis=0))
            if not len(xx):continue
            l,r=int(xx.min()),int(xx.max())
            width=(r-l+1)/W
            # Exclude narrow red decorations and single isolated dots.
            if width<.09:continue
            centered=abs((l+r)/2-W/2)<W*.22
            bands.append((a,b,l,r,pixels,centered))
    if not bands:return None
    root=ET.fromstring(xml)
    types=set()
    for e in root.iter():
        if local(e.tag)=='TextRegion':
            typ=e.get('type')
            if typ:types.add(typ)
    # Red density, multiple distinct bands, and central position help rank,
    # but genuine titles may be black; do not regard low rank as absence.
    rank=sum(min(p/250.,20) * (1.35 if centered else 1.0) for a,b,l,r,p,centered in bands)
    rank+=10*max(0,len(bands)-1)
    best=max(bands,key=lambda x:x[4])
    return dict(score=round(rank,2),red_pixels=count,
        red_fraction=round(count/max(1,(x1-x0)*(y1-y0)),6),
        red_line_bands=len(bands),
        centered_red_bands=sum(b[-1] for b in bands),
        red_bbox=f'{best[2]},{best[0]},{best[3]},{best[1]}',
        existing_region_types=';'.join(sorted(types)),bands=bands)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('images_root',type=Path)
    p.add_argument('output_dir',type=Path)
    p.add_argument('--limit-pages',type=int,default=2000)
    p.add_argument('--max-previews',type=int,default=100)
    p.add_argument('--min-red-pixels',type=int,default=130)
    p.add_argument('--document-ids',type=int,nargs='*')
    a=p.parse_args()
    a.output_dir.mkdir(parents=True,exist_ok=True)
    previews=a.output_dir/'previews';previews.mkdir(exist_ok=True)
    archives=sorted(a.backup_dir.glob('document_*.zip'),key=lambda p:int(p.stem.split('_')[-1]))
    if a.document_ids is not None:archives=[z for z in archives if int(z.stem.split('_')[-1]) in a.document_ids]
    records=[];scanned=0;failures=[]
    for archive in archives:
        if scanned>=a.limit_pages:break
        did=int(archive.stem.split('_')[-1])
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                if scanned>=a.limit_pages:break
                if not member.lower().endswith('.xml') or Path(member).name.lower()=='mets.xml':continue
                scanned+=1
                try:
                    xml=z.read(member);root=ET.fromstring(xml)
                    page=next(x for x in root.iter() if local(x.tag)=='Page')
                    shape=int(page.get('imageWidth')),int(page.get('imageHeight'))
                    ipath=image_for(a.images_root,did,member,shape)
                    if ipath is None:raise ValueError('missing or ambiguous image')
                    im=cv2.imread(str(ipath))
                    if im is None:raise ValueError('image unreadable')
                    found=detect(im,xml,a.min_red_pixels)
                    if found is None:continue
                    bands=found.pop('bands')
                    records.append(dict(document_id=did,source_archive=archive.name,
                        member=member,image=str(ipath),**found,
                        proposed_region_type='Title',decision='unreviewed',review_notes='',
                        _bands=bands))
                except Exception as exc:
                    failures.append(dict(document_id=did,member=member,error=str(exc)))
    records.sort(key=lambda x:x['score'],reverse=True)
    for rank,r in enumerate(records[:a.max_previews],1):
        im=cv2.imread(r['image'])
        if im is None:continue
        H,W=im.shape[:2]
        # Highlight detected red bands but do NOT imply exact title polygons.
        for y0,y1,x0,x1,count,centered in r['_bands']:
            cv2.rectangle(im,(x0,max(0,y0-8)),(x1,min(H-1,y1+8)),(0,255,255),max(2,W//900))
        scale=min(1,1000/W)
        if scale<1:im=cv2.resize(im,(round(W*scale),round(H*scale)),interpolation=cv2.INTER_AREA)
        out=previews/f'{rank:04d}_document_{r["document_id"]}_{Path(r["member"]).stem}.jpg'
        cv2.imwrite(str(out),im)
    with (a.output_dir/'title_candidates.csv').open('w',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader()
        for row in records:writer.writerow({key:row[key] for key in FIELDS})
    (a.output_dir/'scan_summary.json').write_text(json.dumps(dict(
        scanned_pages=scanned,likely_rubricated_pages=len(records),
        previews=min(a.max_previews,len(records)),errors=failures[:30],
        note='Red text is only a candidate signal; non-red titles not covered. Human review required.'),indent=2))
    print(json.dumps(dict(scanned_pages=scanned,candidates=len(records),
                          previews=min(a.max_previews,len(records)),errors=len(failures)),indent=2))
if __name__=='__main__':main()
