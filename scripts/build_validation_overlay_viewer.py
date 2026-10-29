#!/usr/bin/env python3
"""Offline side-by-side PAGE XML polygon reviewer for validation vs Project 6.

Run with the matched-identity CSV and line-pairs CSV. Images are read from
nested validation export ZIPs or the outer validation archive. No source writes.
"""
import argparse,csv,html,io,json,re,zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
import cv2,numpy as np

def lines(raw):
    root=ET.fromstring(raw);out={}
    for e in root.iter():
        if e.tag.rsplit('}',1)[-1]!='TextLine':continue
        c=next((x.get('points') for x in e if x.tag.rsplit('}',1)[-1]=='Coords'),None)
        if not c:continue
        try:
            pts=np.array([list(map(int,t.split(','))) for t in c.split()],dtype=np.int32)
            if len(pts)>=3:out[e.get('id')]=pts
        except ValueError:pass
    return out

def read_image(outer,nested,xml_member):
    stem=Path(xml_member).stem.lower()
    matches=[]
    for z in (nested,outer):
        for n in z.namelist():
            if Path(n).suffix.lower() not in ('.jpg','.jpeg','.png','.tif','.tiff','.webp'):continue
            if Path(n).stem.lower()==stem:
                matches.append((z,n))
    for z,n in matches:
        data=np.frombuffer(z.read(n),np.uint8)
        im=cv2.imdecode(data,cv2.IMREAD_COLOR)
        if im is not None:return im,n
    return None,''

def draw(img,polys,color,highlight=None):
    out=img.copy()
    for ident,pts in polys.items():
        cv2.polylines(out,[pts],True,color,2,cv2.LINE_AA)
    if highlight:
        for ident in highlight:
            if ident in polys:cv2.polylines(out,[polys[ident]],True,(0,0,255),4,cv2.LINE_AA)
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument('validation_zip',type=Path)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('identity_csv',type=Path)
    p.add_argument('line_pairs_csv',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--manuscripts',nargs='+',default=['sinai_217','sinai_218','sinai_221','sinai_212','sinai_272'])
    p.add_argument('--max-pages',type=int,default=30)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    with a.identity_csv.open(newline='',encoding='utf-8') as f:
        identities=[r for r in csv.DictReader(f) if r['status']=='matched' and r['manuscript'] in a.manuscripts]
    poor=defaultdict(list)
    with a.line_pairs_csv.open(newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if float(r['polygon_iou'])<.5:poor[(r['manuscript'],r['folio'])].append(r)
    identities.sort(key=lambda r:len(poor[(r['manuscript'],r['validation_folio'])]),reverse=True)
    identities=identities[:a.max_pages]
    cards=[];report=[];rawz={};valz={}
    try:
        with zipfile.ZipFile(a.validation_zip) as outer:
            for ix,r in enumerate(identities):
                try:
                    ve=r['validation_export']
                    if ve not in valz:valz[ve]=zipfile.ZipFile(io.BytesIO(outer.read(ve)))
                    if r['archive'] not in rawz:rawz[r['archive']]=zipfile.ZipFile(a.backup_dir/r['archive'])
                    vz=valz[ve];rz=rawz[r['archive']]
                    val=lines(vz.read(r['validation_folio']))
                    raw=lines(rz.read(r['xml_member']))
                    img,name=read_image(outer,vz,r['validation_folio'])
                    if img is None:
                        report.append(dict(manuscript=r['manuscript'],folio=r['validation_folio'],issue='image_not_found'))
                        continue
                    bad=poor[(r['manuscript'],r['validation_folio'])]
                    highlight_raw={x['raw_line'] for x in bad}
                    highlight_val={x['validation_line'] for x in bad}
                    image_name=f"{ix:03d}_{r['manuscript']}_{Path(r['validation_folio']).stem}.jpg"
                    raw_image=draw(img,raw,(255,0,0),highlight_raw)
                    val_image=draw(img,val,(0,155,255),highlight_val)
                    # Keep full image on disk; HTML browser handles zoom.
                    merged=np.concatenate([raw_image,val_image],axis=1)
                    cv2.imwrite(str(a.out/image_name),merged,[cv2.IMWRITE_JPEG_QUALITY,89])
                    title=f"{r['manuscript']} / {Path(r['validation_folio']).name}"
                    cards.append((title,image_name,len(bad),len(raw),len(val)))
                    report.append(dict(manuscript=r['manuscript'],folio=r['validation_folio'],
                                       status='rendered',image_source=name,major_pairs=len(bad)))
                except (OSError,ValueError,KeyError,zipfile.BadZipFile,ET.ParseError,cv2.error) as err:
                    report.append(dict(manuscript=r['manuscript'],folio=r['validation_folio'],issue=str(err)))
    finally:
        for z in list(rawz.values())+list(valz.values()):z.close()
    entries=''.join('<article><h2>'+html.escape(t)+'</h2><p>Major paired differences: '+str(n)+
                    ' · raw lines: '+str(nraw)+' · validation lines: '+str(nval)+
                    '</p><a href="'+html.escape(fn)+'" target="_blank"><img loading="lazy" src="'+html.escape(fn)+'"></a></article>'
                    for t,fn,n,nraw,nval in cards)
    doc='''<!doctype html><html><meta charset="utf-8"><title>Sinai line segmentation side-by-side</title>
<style>body{font:15px system-ui;max-width:1400px;margin:30px auto;padding:0 20px;background:#f5f5f5}
article{background:white;padding:16px;margin-bottom:24px;border-radius:10px}
img{max-width:100%;height:auto}h2{margin:0}p{color:#555}</style>
<h1>Sinai original vs validation PAGE XML</h1>
<p>Left: Project 6 raw line polygons in blue. Right: validation polygons in orange.
Red boundaries mark candidate matched lines with IoU below 0.5.
These are not proven correction labels. Click an image for full resolution.</p>'''+entries+'</html>'
    (a.out/'index.html').write_text(doc,encoding='utf-8')
    (a.out/'render_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(f'Rendered {len(cards)} / {len(identities)} pages to {a.out/"index.html"}')
    if len(cards)<len(identities):print('Review render_report.json for skipped pages.')

if __name__=='__main__':main()
