#!/usr/bin/env python3
"""Controlled per-line Kraken repolygonization comparison (read-only).

Compares original, all-baselines at 1200, and individual baseline with neighboring
baselines and its PAGE TextRegion polygon as supplementary hard boundaries.
THIS IS NOT an exact port of eScriptorium make_masks: its Django neighbor
selection and line-type convention must be verified in the local source.
"""
import argparse,csv,io,json,zipfile,hashlib,inspect
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
import numpy as np
from kraken.lib.segmentation import calculate_polygonal_environment
from pilot_kraken_mask_recalc import get,load_image,closest

def bbox(poly):
    a=np.asarray(poly,dtype=float)
    return float(a[:,0].min()),float(a[:,1].min()),float(a[:,0].max()),float(a[:,1].max())

def eligible_neighbor(line,other):
    # Fixed spatial screen, deliberately exposed as a sensitivity parameter.
    a=bbox(line['baseline']);b=bbox(other['baseline'])
    width=max(1,a[2]-a[0]);height=max(1,a[3]-a[1])
    xgap=max(0,a[0]-b[2],b[0]-a[2]);ygap=max(0,a[1]-b[3],b[1]-a[3])
    return xgap < max(80,.25*width) and ygap < max(200,4*height)

def one_line(im,line,others,topline):
    context=[other['baseline'] for other in others if eligible_neighbor(line,other)]
    if line['region'] and len(line['region'])>=3:
        context.append(line['region'])
    return calculate_polygonal_environment(im,[line['baseline']],
            suppl_obj=context or None,scale=(1200,0),topline=topline)[0]

def score(pred,ref):
    pairs=closest(pred,ref)
    vals=[s for _,_,s in pairs]
    return dict(paired_lines=len(vals),mean_paired_iou=round(float(np.mean(vals)),5) if vals else 0,
                matched_iou_sum=round(float(sum(vals)),5),
                reference_normalized_iou=round(float(sum(vals)/len(ref)),5) if ref else 0,
                unmatched_reference=len(ref)-len({j for _,j,_ in pairs}),
                unmatched_proposals=sum(bool(x) for x in pred)-len({i for i,_,_ in pairs}))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('validation_zip',type=Path)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('identity_csv',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--manuscripts',nargs='+',default=['sinai_217','sinai_218','sinai_221','sinai_212','sinai_272'])
    p.add_argument('--max-pages',type=int,default=10)
    p.add_argument('--local-models',type=Path,default=Path.home()/'escriptorium-local/runtime/escriptorium-src/app/apps/core/models.py')
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    if a.local_models.is_file():
        text=a.local_models.read_text(errors='replace')
        at=text.find('def make_masks(')
        if at<0:at=text.find('def make_masks (')
        if at>=0:
            # Extraction is informational; never execute local project code.
            snippet=text[at:at+8500]
            (a.out/'local_make_masks_excerpt.txt').write_text(snippet)
            print('Saved local implementation excerpt for parameter review.')
        else:
            print('WARNING: make_masks definition not found in',a.local_models)
    else:print('WARNING: local eScriptorium source unavailable:',a.local_models)
    with a.identity_csv.open(newline='',encoding='utf8') as f:
        rows=[r for r in csv.DictReader(f) if r['status']=='matched' and r['manuscript'] in a.manuscripts][:a.max_pages]
    allscores=[];failures=[];rawz={};valz={}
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
                    original=get(rr);ref=[x['polygon'] for x in get(vr) if len(x['polygon'])>=3]
                    page=next(e for e in rr.iter() if e.tag.rsplit('}',1)[-1]=='Page')
                    size=int(page.get('imageHeight')),int(page.get('imageWidth'))
                    im,imgname=load_image(outer,valz[ve],row['validation_folio'],size)
                    if im is None:raise ValueError('No matching-size image')
                    if not original or not ref:raise ValueError('No input baseline or reference polygons')
                    raw=[x['polygon'] for x in original]
                    baselines=[x['baseline'] for x in original]
                    global1200=calculate_polygonal_environment(im,baselines,scale=(1200,0),topline=False)
                    regional=[one_line(im,line,original[:i]+original[i+1:],False) for i,line in enumerate(original)]
                    for method,polygons in [('raw',raw),('all_baselines_1200',global1200),('per_line_context_1200',regional)]:
                        allscores.append(dict(manuscript=row['manuscript'],folio=row['validation_folio'],
                                              method=method,**score(polygons,ref)))
                    print('Completed',label,flush=True)
                except Exception as e:
                    failures.append(dict(page=label,error=str(e)));print('SKIPPED',label,e,flush=True)
        finally:
            for z in list(rawz.values())+list(valz.values()):z.close()
    if allscores:
        with (a.out/'results.csv').open('w',newline='',encoding='utf8') as f:
            w=csv.DictWriter(f,fieldnames=list(allscores[0]));w.writeheader();w.writerows(allscores)
    by=defaultdict(list)
    for r in allscores:by[r['method']].append(r)
    summary={'pages_tested':len({(r['manuscript'],r['folio']) for r in allscores}),
       'methods':{m:{'mean_paired_iou':round(float(np.mean([r['mean_paired_iou'] for r in v])),5),
                     'mean_reference_normalized_iou':round(float(np.mean([r['reference_normalized_iou'] for r in v])),5),
                     'total_unmatched_reference':sum(r['unmatched_reference'] for r in v),
                     'total_unmatched_proposals':sum(r['unmatched_proposals'] for r in v)}
                  for m,v in by.items()},
       'failures':failures,
       'limitations':['Per-line neighbor selection is a distance heuristic, NOT verified eScriptorium make_masks().',
         'Topline=False is assumed; confirm project line convention.',
         'Reference is visually preferred but not independently certified ground truth.',
         'Matching uses greedy IoU and may misassign split/merged lines.',
         'No PAGE XML, input image, or database has been modified.']}
    (a.out/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
