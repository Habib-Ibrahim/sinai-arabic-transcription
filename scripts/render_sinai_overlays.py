#!/usr/bin/env python3
"""Read-only PAGE XML line overlays and contact sheet."""
import argparse, csv, html, json, xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image, ImageDraw

def tag(e): return e.tag.rsplit('}', 1)[-1]
def render(r, out, maxwidth):
    x, image = Path(r['selected_xml']), Path(r['selected_image'])
    root = ET.parse(x).getroot()
    page = next((e for e in root.iter() if tag(e)=='Page'), None)
    if page is None: raise ValueError('No PAGE element')
    with Image.open(image) as opened:
        im = opened.convert('RGB')
    size = (int(page.get('imageWidth')), int(page.get('imageHeight')))
    if im.size != size: raise ValueError(f'dimensions {im.size} vs {size}')
    factor = min(1, maxwidth/im.width)
    if factor < 1: im.thumbnail((maxwidth, round(im.height*factor)))
    draw = ImageDraw.Draw(im, 'RGBA')
    count=0
    for line in page.iter():
        if tag(line)!='TextLine': continue
        c=next((v for v in line if tag(v)=='Coords'), None)
        if c is None or not c.get('points'): continue
        pts=[]
        for pair in c.get('points').split():
            a,b=pair.split(',');pts.append((round(float(a)*factor),round(float(b)*factor)))
        if len(pts)<3:continue
        draw.polygon(pts, fill=(0,175,70,25))
        draw.line(pts+[pts[0]], fill=(240,20,20,230), width=2)
        count+=1
    file=f"doc{r['document_id']}_{Path(r['page']).stem}.jpg"
    im.save(out/file, quality=86)
    return file,count

def main():
    p=argparse.ArgumentParser();p.add_argument('manifest',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--max-width',type=int,default=1600);args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    with args.manifest.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    cards=[];errors=[]
    for r in rows:
        try:
            file,n=render(r,args.output,args.max_width)
            label=f"Document {r['document_id']} — {r['page']} — {n} lines"
            cards.append(f'<article><a href="{html.escape(file)}"><img loading="lazy" src="{html.escape(file)}"></a><p><b>{html.escape(label)}</b><br>{html.escape(r["manuscript_archive"])}<br>{html.escape(r["image_evidence"])}</p></article>')
            print('OK',label)
        except Exception as e:
            errors.append({'document_id':r.get('document_id'),'page':r.get('page'),'error':str(e)})
            print('ERROR',r.get('document_id'),str(e))
    (args.output/'errors.json').write_text(json.dumps(errors,indent=2),encoding='utf-8')
    style='body{font:16px system-ui;margin:24px;background:#f7f7f7}section{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:16px}article{background:white;padding:12px;border:1px solid #ddd;border-radius:8px}img{width:100%;height:320px;object-fit:contain}p{overflow-wrap:anywhere;font-size:13px}'
    content=f'<!doctype html><html><meta charset="utf-8"><title>Sinai overlays</title><style>{style}</style><h1>Sinai Arabic segmentation overlays</h1><p>Red contours represent original PAGE XML polygons. No correction applied.</p><section>'+''.join(cards)+'</section></html>'
    (args.output/'index.html').write_text(content,encoding='utf-8')
    print(f'Rendered {len(cards)} / {len(rows)}; errors {len(errors)}. Open {args.output / "index.html"}')
if __name__=='__main__':main()