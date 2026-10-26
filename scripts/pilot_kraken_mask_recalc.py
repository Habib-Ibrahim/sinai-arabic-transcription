#!/usr/bin/env python3
"""Pilot: recompute line masks with Kraken from *original* PAGE baselines.

Uses one image for both raw and validation geometry. Writes only images/CSV.
Never updates eScriptorium or source XML. Baseline/region context is taken
from source PAGE XML; compare 1200 vs 1800 without rerunning segmentation.
"""
import argparse,csv,io,json,zipfile
from pathlib import Path
from collections import defaultdict
import xml.etree.ElementTree as ET
import cv2,numpy as np
from PIL import Image
from kraken.lib.segmentation import calculate_polygonal_environment

def typ(e):return e.tag.rsplit('}',1)[-1]
def points(s):
    try:return [tuple(map(int,p.split(','))) for p in s.split()]
    except (ValueError,AttributeError):return []
def get(root):
    lines=[];blocks={}
    for reg in root.iter():
        if typ(reg)!='TextRegion':continue
        co=next((c for c in reg if typ(c)=='Coords'),None)
        if co is not None:blocks[reg.get('id')]=points(co.get('points'))
    def visit(node,parent=None):
        current=parent
        if typ(node)=='TextRegion':current=blocks.get(node.get('id'))
        if typ(node)=='TextLine':
            bl=next((c for c in node if typ(c)=='Baseline'),None)
            co=next((c for c in node if typ(c)=='Coords'),None)
            if bl is not None and points(bl.get('points')):
                lines.append(dict(id=node.get('id'),baseline=points(bl.get('points')),
                  polygon=points(co.get('points')) if co is not None else [],region=current))
        for child in node:visit(child,current)
    visit(root)
    return lines

def load_image(outer,inner,page,expected):
    stem=Path(page).stem.casefold()
    for z in (inner,outer):
        for name in z.namelist():
            if Path(name).stem.casefold()!=stem or Path(name).suffix.lower() not in ('.jpg','.jpeg','.png','.tif','.tiff','.webp'):continue
            im=cv2.imdecode(np.frombuffer(z.read(name),np.uint8),cv2.IMREAD_GRAYSCALE)
            if im is not None and im.shape==expected:return Image.fromarray(im),name
    return None,None

def bbox_overlap(a,b):
    if len(a)<3 or len(b)<3:return (None,None)
    a=np.asarray(a,np.int32);b=np.asarray(b,np.int32)
    minx=int(min(a[:,0].min(),b[:,0].min()));miny=int(min(a[:,1].min(),b[:,1].min()))
    maxx=int(max(a[:,0].max(),b[:,0].max()));maxy=int(max(a[:,1].max(),b[:,1].max()))
    w=maxx-minx+3;h=maxy-miny+3
    if w*h>30_000_000:return (None,None)
    m=np.zeros((h,w),np.uint8);n=m.copy()
    cv2.fillPoly(m,[a-[minx,miny]],1)
    cv2.fillPoly(n,[b-[minx,miny]],1)
    intersection=int((m&n).sum());area_m=int(m.sum());area_n=int(n.sum())
    return (intersection/(area_m+area_n-intersection),int(np.count_nonzero(m!=n))) if area_m+area_n>intersection else (None,None)

def closest(proposed,reference,threshold=.2):
    # One-to-one matching by geometry; no line ID assumption.
    possibilities=[]
    for i,v in enumerate(proposed):
        if not v:continue
        for j,r in enumerate(reference):
            iou,_=bbox_overlap(v,r)
            if iou is not None and iou>=threshold:possibilities.append((iou,i,j))
    usedp=set();usedr=set();out=[]
    for score,i,j in sorted(possibilities,reverse=True):
        if i not in usedp and j not in usedr:
            usedp.add(i);usedr.add(j);out.append((i,j,score))
    return out

def recalc(im,lines,scale):
    # Reproduce the documented Kraken primitive at one scale, with ALL
    # baselines as potential mutual boundaries; unlike eScriptorium's per-line
    # neighboring-context invocation this is a controlled approximation.
    baselines=[x['baseline'] for x in lines]
    polygons=calculate_polygonal_environment(im,baselines,scale=(scale,0),topline=False)
    return polygons

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('validation_zip',type=Path)
    ap.add_argument('backup_dir',type=Path)
    ap.add_argument('identity_csv',type=Path)
    ap.add_argument('out',type=Path)
    ap.add_argument('--manuscripts',nargs='+',default=['sinai_217','sinai_218','sinai_221','sinai_212','sinai_272'])
    ap.add_argument('--max-pages',type=int,default=10)
    ap.add_argument('--scales',type=int,nargs='+',default=[1200,1800])
    a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    with a.identity_csv.open(encoding='utf-8',newline='') as f:
        rows=[r for r in csv.DictReader(f) if r['status']=='matched' and r['manuscript'] in a.manuscripts][:a.max_pages]
    data=[];fails=[];rawz={};valz={}
    with zipfile.ZipFile(a.validation_zip) as outer:
        try:
            for row in rows:
                label=row['manuscript']+'_'+Path(row['validation_folio']).stem
                try:
                    archive=row['archive'];ve=row['validation_export']
                    if archive not in rawz:rawz[archive]=zipfile.ZipFile(a.backup_dir/archive)
                    if ve not in valz:valz[ve]=zipfile.ZipFile(io.BytesIO(outer.read(ve)))
                    rawroot=ET.fromstring(rawz[archive].read(row['xml_member']))
                    valroot=ET.fromstring(valz[ve].read(row['validation_folio']))
                    rawlines=get(rawroot);vlines=get(valroot)
                    page=next(e for e in rawroot.iter() if typ(e)=='Page')
                    shape=int(page.get('imageHeight')),int(page.get('imageWidth'))
                    im,imgname=load_image(outer,valz[ve],row['validation_folio'],shape)
                    if im is None:raise ValueError('No image matching PAGE width and height; no resampling permitted')
                    valid=[x['polygon'] for x in vlines if len(x['polygon'])>=3]
                    if not rawlines:raise ValueError('No valid baselines')
                    original=[x['polygon'] for x in rawlines]
                    for method,proposed in [('raw',original)]+[(f'recalc_{s}',recalc(im,rawlines,s)) for s in a.scales]:
                        matched=closest(proposed,valid)
                        scores=[x[2] for x in matched]
                        data.append(dict(manuscript=row['manuscript'],folio=row['validation_folio'],
                          method=method,image_source=imgname,raw_baselines=len(rawlines),
                          reference_polygons=len(valid),proposal_polygons=sum(bool(x) for x in proposed),
                          paired_lines=len(matched),
                          mean_iou=round(float(np.mean(scores)),5) if scores else 0,
                          median_iou=round(float(np.median(scores)),5) if scores else 0,
                          unmatched_reference=len(valid)-len({j for _,j,_ in matched}),
                          unmatched_proposal=sum(bool(x) for x in proposed)-len({i for i,_,_ in matched})))
                    print(label,'completed',flush=True)
                except Exception as exc:
                    fails.append(dict(page=label,error=str(exc)))
                    print('SKIPPED',label,exc,flush=True)
        finally:
            for z in list(rawz.values())+list(valz.values()):z.close()
    if data:
        with (a.out/'results.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    (a.out/'failures.json').write_text(json.dumps(fails,indent=2))
    summary=defaultdict(list)
    for r in data:summary[r['method']].append(r['mean_iou'])
    report={'pages_tested':len(set((r['manuscript'],r['folio']) for r in data)),
            'mean_page_iou_by_method':{k:round(float(np.mean(v)),5) for k,v in summary.items()},
            'failures':len(fails),'note':'Pilot approximation: all baselines, topline=False. Not equivalent to exact eScriptorium make_masks() neighbor and region context. No saved PAGE XML.'}
    (a.out/'summary.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
