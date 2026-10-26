#!/usr/bin/env python3
"""Replicate the supplied eScriptorium make_masks() Kraken call, read-only.

Exact context: each line receives ALL other baselines + its own region polygon
(closed); Kraken scale=(1200,0). The user must supply the document's actual
line_offset (baseline/topline/centerline). This script does not save XML or
call Django. It compares against separately exported validation polygons.
"""
import argparse,csv,io,json,zipfile
from pathlib import Path
from collections import defaultdict
from xml.etree import ElementTree as ET
import cv2,numpy as np
from kraken.lib.segmentation import calculate_polygonal_environment
from pilot_kraken_mask_recalc import get,load_image,closest
from compare_per_line_recalculation import score

def recompute(im, lines, topline):
    result=[]
    for i,line in enumerate(lines):
        context=[other['baseline'] for j,other in enumerate(lines) if i!=j]
        if line['region']:
            # eScriptorium poly.append(poly[0]) closes the region. Copy first:
            # no mutation of the PAGE object, no cumulative closing points.
            region=list(map(tuple,line['region']))
            context.append(region+[region[0]])
        shapes=calculate_polygonal_environment(
            im,[line['baseline']],suppl_obj=context,scale=(1200,0),topline=topline)
        shape=shapes[0] if shapes else []
        if shape and len(shape)>50:
            # Match eScriptorium's approximate_polygon(np.array(mask), 2)
            # via OpenCV approximatePolyDP tolerance=2. Verify exact
            # approximate_polygon import in local models.py before claiming
            # byte-for-byte compatibility.
            approx=cv2.approxPolyDP(np.asarray(shape,np.float32).reshape(-1,1,2),
                                     epsilon=2,closed=True)
            shape=np.rint(approx.reshape(-1,2)).astype(int).tolist()
        result.append(shape if len(shape)>=3 else [])
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument('validation_zip',type=Path)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('identity_csv',type=Path)
    p.add_argument('output_dir',type=Path)
    p.add_argument('--line-offset',required=True,choices=('baseline','topline','centerline'),
                   help='Set from eScriptorium Document.line_offset, not guessed')
    p.add_argument('--max-pages',type=int,default=10)
    p.add_argument('--manuscripts',nargs='+',
                   default=['sinai_217','sinai_218','sinai_221','sinai_212','sinai_272'])
    a=p.parse_args();a.output_dir.mkdir(parents=True,exist_ok=True)
    topline={'baseline':False,'topline':True,'centerline':None}[a.line_offset]
    with a.identity_csv.open(encoding='utf8',newline='') as f:
        rows=[r for r in csv.DictReader(f) if r['status']=='matched' and
              r['manuscript'] in a.manuscripts][:a.max_pages]
    out=[];fail=[];rawz={};valz={}
    with zipfile.ZipFile(a.validation_zip) as outer:
        try:
            for row in rows:
                label=row['manuscript']+'/'+row['validation_folio']
                try:
                    ar=row['archive'];ve=row['validation_export']
                    if ar not in rawz:rawz[ar]=zipfile.ZipFile(a.backup_dir/ar)
                    if ve not in valz:valz[ve]=zipfile.ZipFile(io.BytesIO(outer.read(ve)))
                    rr=ET.fromstring(rawz[ar].read(row['xml_member']))
                    vr=ET.fromstring(valz[ve].read(row['validation_folio']))
                    source=get(rr);ref=[l['polygon'] for l in get(vr) if len(l['polygon'])>=3]
                    page=next(x for x in rr.iter() if x.tag.rsplit('}',1)[-1]=='Page')
                    shape=(int(page.get('imageHeight')),int(page.get('imageWidth')))
                    im,name=load_image(outer,valz[ve],row['validation_folio'],shape)
                    if im is None:raise ValueError('No validation image of matching size')
                    if not source or not ref:raise ValueError('Missing source baseline or reference polygon')
                    original=[l['polygon'] for l in source]
                    globalmask=calculate_polygonal_environment(im,
                          [l['baseline'] for l in source],scale=(1200,0),topline=topline)
                    contextual=recompute(im,source,topline)
                    for method,polygons in [('raw',original),('all_baselines',globalmask),
                                            ('escriptorium_context',contextual)]:
                        out.append(dict(manuscript=row['manuscript'],folio=row['validation_folio'],
                            method=method,**score(polygons,ref)))
                    print('Completed',label,flush=True)
                except Exception as exc:
                    fail.append(dict(page=label,error=str(exc)))
                    print('SKIPPED',label,exc,flush=True)
        finally:
            for z in list(rawz.values())+list(valz.values()):z.close()
    if out:
        with (a.output_dir/'results.csv').open('w',encoding='utf8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
    methods=defaultdict(list)
    for r in out:methods[r['method']].append(r)
    summary=dict(pages_tested=len({(r['manuscript'],r['folio']) for r in out}),
        line_offset=a.line_offset,results={
            k:dict(mean_paired_iou=round(float(np.mean([v['mean_paired_iou'] for v in x])),5),
             mean_reference_normalized_iou=round(float(np.mean([v['reference_normalized_iou'] for v in x])),5),
             unmatched_reference=sum(v['unmatched_reference'] for v in x),
             unmatched_proposals=sum(v['unmatched_proposals'] for v in x))
            for k,x in methods.items()},failures=fail,
        limitations=['Page XML region association approximates the source block foreign key.',
                     'OpenCV approxPolyDP may differ from the locally imported approximate_polygon.',
                     'Line offset must be confirmed from eScriptorium DB.',
                     'Read-only; evaluation uses approximate greedy polygon matching.'])
    (a.output_dir/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
