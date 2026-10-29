#!/usr/bin/env python3
"""Diagnose missing dots near a PAGE XML line without changing its polygons.

Generates a large annotated crop and a table of connected-component candidates,
including WHY each is excluded under current v3 preliminary criteria.
"""
import argparse
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageOps, ImageDraw

def local(tag): return tag.rsplit('}',1)[-1]

def linepoints(line):
    c=next((x for x in line if local(x.tag)=='Coords'),None)
    if c is None or not c.get('points'): return None
    return np.array([tuple(map(int,s.split(','))) for s in c.get('points').split()],np.int32)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('manifest',type=Path)
    ap.add_argument('document_id')
    ap.add_argument('line_id')
    ap.add_argument('output',type=Path)
    ap.add_argument('--reach',type=int,default=32,help='Diagnostic search radius; no XML modifications')
    args=ap.parse_args()
    with args.manifest.open(encoding='utf-8-sig',newline='') as f:
        matches=[r for r in csv.DictReader(f) if str(r['document_id'])==str(args.document_id)]
    if len(matches)!=1: ap.error('Document ID must match exactly one manifest row')
    row=matches[0]
    root=ET.parse(row['selected_xml']).getroot()
    all_lines=[(e,linepoints(e)) for e in root.iter() if local(e.tag)=='TextLine']
    all_lines=[(e,p) for e,p in all_lines if p is not None and len(p)>=3]
    target=next(((e,p) for e,p in all_lines if e.get('id')==args.line_id),None)
    if target is None: ap.error('Line ID not found in original PAGE XML')
    with Image.open(row['selected_image']) as im:
        rgb=np.asarray(ImageOps.exif_transpose(im).convert('RGB'))
    h_img,w_img=rgb.shape[:2]
    _,pts=target
    x,y,w,h=cv2.boundingRect(pts)
    pad=args.reach+12
    x0,y0=max(0,x-pad),max(0,y-pad)
    x1,y1=min(w_img,x+w+pad),min(h_img,y+h+pad)
    crop=rgb[y0:y1,x0:x1].copy()
    gray=cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)
    original=np.zeros(gray.shape,np.uint8)
    cv2.fillPoly(original,[pts-[x0,y0]],1)
    other=np.zeros_like(original)
    for line,p in all_lines:
        if line.get('id')==args.line_id:continue
        cv2.fillPoly(other,[p-[x0,y0]],1)
    exclusion=cv2.dilate(other,np.ones((5,5),np.uint8))
    threshold,_=cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV|cv2.THRESH_OTSU)
    _,binary=cv2.threshold(gray,threshold,255,cv2.THRESH_BINARY_INV)
    n,labels,stats,centroids=cv2.connectedComponentsWithStats(binary,8)
    distances=cv2.distanceTransform((1-original)*255,cv2.DIST_L2,3)
    annotated=Image.fromarray(crop).resize((crop.shape[1]*2,crop.shape[0]*2),Image.Resampling.NEAREST)
    draw=ImageDraw.Draw(annotated)
    contour=(pts-[x0,y0])*2
    draw.line([tuple(map(int,p)) for p in contour]+[tuple(map(int,contour[0]))],fill=(20,100,250),width=2)
    outcomes=[]
    for i in range(1,n):
        cx,cy,cw,ch,area=map(int,stats[i])
        comp=labels[cy:cy+ch,cx:cx+cw]==i
        outside=comp & (original[cy:cy+ch,cx:cx+cw]==0)
        outside_frac=float(outside.sum()/area) if area else 0
        d=distances[cy:cy+ch,cx:cx+cw][outside]
        distance=float(d.min()) if d.size else None
        if distance is None or distance>args.reach:continue
        overlapping=bool(np.any(exclusion[cy:cy+ch,cx:cx+cw][comp]))
        xpos=cx+cw/2+x0
        reasons=[]
        if area<2 or area>max(6,.1*h*h) or cw>.85*h or ch>.85*h: reasons.append('size_or_shape')
        if outside_frac<.70: reasons.append('mostly_inside_polygon')
        if not (x+.05*w<=xpos<=x+.95*w):reasons.append('horizontal_margin')
        current_reach=max(2,min(12,round(h*.4)))
        if d.size and (d.min()>current_reach or d.max()>current_reach+2):
            reasons.append('distance_v3')
        if overlapping:reasons.append('neighbor_exclusion')
        if not reasons: reasons=['passes_preliminary_v3']
        outcomes.append({'component':i,'area_px':area,'bbox_global':[cx+x0,cy+y0,cw,ch],
          'outside_fraction':round(outside_frac,3),'nearest_distance_px':round(distance,2),
          'overlaps_neighbor_exclusion':overlapping,'reasons':reasons})
        if outside_frac>=.5:
            col=(10,140,40) if reasons==['passes_preliminary_v3'] else (225,40,35)
            draw.rectangle((2*cx,2*cy,2*(cx+cw),2*(cy+ch)),outline=col,width=2)
            draw.text((2*cx, max(0,2*cy-15)),str(i),fill=col,stroke_width=1,stroke_fill='white')
    args.output.mkdir(parents=True,exist_ok=True)
    imgpath=args.output/f'doc{args.document_id}_{args.line_id}_diagnostic.png'
    annotated.save(imgpath)
    payload={'document_id':args.document_id,'line_id':args.line_id,'source_image':row['selected_image'],
       'source_xml':row['selected_xml'],'threshold':float(threshold),'components':outcomes}
    reportpath=args.output/f'doc{args.document_id}_{args.line_id}_diagnostic.json'
    reportpath.write_text(json.dumps(payload,indent=2),encoding='utf-8')
    print(f'{len(outcomes)} nearby components; image: {imgpath}; JSON: {reportpath}')
    print('Blue: original polygon; green: passes preliminary v3; red: excluded; labels link to JSON.')
    print('Components that touch existing writing can be merged with its connected ink and therefore absent as separate dots.')
if __name__=='__main__':main()
