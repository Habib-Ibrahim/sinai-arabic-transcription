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
    allowed={'.jpg','.jpeg','.png','.tif','.tiff','.webp'}
    stem=Path(member).stem.casefold()
    choices=[p for p in folder.iterdir() if p.is_file() and p.stem.casefold()==stem and p.suffix.lower() in allowed]
    valid=[]
    for p in choices:
        try:
            # Full image dimensions checked using Pillow header only.
            from PIL import Image
            with Image.open(p) as hdr:
                if hdr.size==size:valid.append(p)
        except Exception:continue
    return valid[0] if len(valid)==1 else None

def detect(image, xml, min_red):
    # Work at a consistent resolution: absolute pixel thresholds from full
    # resolution images would not be comparable between manuscripts.
    H0,W0=image.shape[:2]
    scale=min(1.0,1000/max(H0,W0))
    if scale<1:
        image=cv2.resize(image,(round(W0*scale),round(H0*scale)),
                         interpolation=cv2.INTER_AREA)
    H,W=image.shape[:2]
    b,g,r=cv2.split(image.astype(np.int16))
    hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    # Distinct RED excess, not HSV red alone. Yellowed parchment can have hue
    # near red but should not have red strongly exceeding both G and B.
    red=((r-g>=32)&(r-b>=48)&(hsv[:,:,1]>=90)&
         (hsv[:,:,2]>=55)&(hsv[:,:,0]<=12))
    # Reject isolated pixels and parchment texture, retain small connected ink.
    red=cv2.morphologyEx(red.astype(np.uint8),cv2.MORPH_OPEN,
                         cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2,2)))>0
    x0,x1=int(W*.09),int(W*.91)
    y0,y1=int(H*.055),int(H*.94)
    red[:y0]=False;red[y1:]=False;red[:,:x0]=False;red[:,x1:]=False
    # min_red applies to normalized-resolution pixels.
    count=int(red.sum())
    if count<min_red:return None
    row_counts=red.sum(axis=1).astype(np.float32)
    win=max(5,round(H*.012))
    smooth=np.convolve(row_counts,np.ones(win,dtype=float)/win,mode='same')
    # A real rubricated line must have a sustained horizontal concentration,
    # rather than scattering red pixels throughout the photograph.
    active=smooth>=max(5.,W*.009)
    ys=np.flatnonzero(active)
    if not len(ys):return None
    clusters=np.split(ys,np.where(np.diff(ys)>max(4,int(H*.009)))[0]+1)
    bands=[]
    for group in clusters:
        if len(group)<max(5,round(H*.008)):continue
        a=max(y0,int(group.min())-5);bnd=min(y1,int(group.max())+6)
        if bnd-a>H*.115:continue
        pixels=int(red[a:bnd,:].sum())
        if pixels<max(min_red,180):continue
        xx=np.flatnonzero(red[a:bnd,:].any(axis=0))
        if len(xx)<2:continue
        left,right=int(xx.min()),int(xx.max())
        width=(right-left+1)/W
        if width<.16 or width>.90:continue
        # A title-like line needs red pixel mass across multiple x-bins,
        # not just one red stamp/stain stretched vertically.
        bins=np.array_split(red[a:bnd,left:right+1],12,axis=1)
        occupied=sum(int(z.sum())>=max(7,pixels*.025) for z in bins)
        if occupied<5:continue
        centered=abs((left+right)/2-W/2)<W*.18
        density=pixels/max(1,(bnd-a)*(right-left+1))
        if density<.014:continue
        bands.append((a,bnd,left,right,pixels,centered))
    if not bands:return None
    root=ET.fromstring(xml)
    types={e.get('type') for e in root.iter()
           if local(e.tag)=='TextRegion' and e.get('type')}
    # Rank concentrated lines; avoid rewarding distributed red across a page.
    best=max(bands,key=lambda v:v[4])
    score=sum(min(v[4]/220.,15)*(1.25 if v[5] else 1) for v in bands)
    score+=5*min(3,len(bands)-1)
    return dict(score=round(float(score),2),red_pixels=count,
        red_fraction=round(count/max(1,(x1-x0)*(y1-y0)),6),
        red_line_bands=len(bands),
        centered_red_bands=sum(int(b[-1]) for b in bands),
        red_bbox=','.join(map(str,(round(best[2]/scale),round(best[0]/scale),
                                   round(best[3]/scale),round(best[1]/scale)))),
        existing_region_types=';'.join(sorted(types)),
        bands=[(round(a/scale),round(b/scale),round(l/scale),
                round(r/scale),pix,centered)
               for a,b,l,r,pix,centered in bands])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('images_root',type=Path)
    p.add_argument('output_dir',type=Path)
    p.add_argument('--limit-pages',type=int,default=2000)
    p.add_argument('--max-previews',type=int,default=100)
    p.add_argument('--min-red-pixels',type=int,default=180,
                   help='Red pixels at normalized max dimension 1000')
    p.add_argument('--document-ids',type=int,nargs='*')
    a=p.parse_args()
    a.output_dir.mkdir(parents=True,exist_ok=True)
    previews=a.output_dir/'previews';previews.mkdir(exist_ok=True)
    archives=sorted(a.backup_dir.glob('document_*.zip'),key=lambda p:int(p.stem.split('_')[-1]))
    if a.document_ids is not None:archives=[z for z in archives if int(z.stem.split('_')[-1]) in a.document_ids]
    records=[];scanned=0;failures=[];matched_images=0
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
                    matched_images+=1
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
        scanned_pages=scanned,images_analyzed=matched_images,
        pages_rejected_by_detector=matched_images-len(records),
        likely_rubricated_pages=len(records),
        previews=min(a.max_previews,len(records)),errors=failures[:30],
        note='Red text is only a candidate signal; non-red titles not covered. Human review required.'),indent=2))
    print(json.dumps(dict(scanned_pages=scanned,images_analyzed=matched_images,
                          rejected=matched_images-len(records),candidates=len(records),
                          previews=min(a.max_previews,len(records)),errors=len(failures)),indent=2))
if __name__=='__main__':main()
