#!/usr/bin/env python3
"""Build an offline interactive HTML review of line-pair IoU results.

Uses existing line_pairs.csv and page_comparisons.csv, not images.
Identify extreme cases for subsequent visual verification.
"""
import argparse,csv,html,json
from collections import defaultdict
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument('line_pairs',type=Path)
    p.add_argument('page_comparisons',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    with a.line_pairs.open(encoding='utf8',newline='') as f: pairs=list(csv.DictReader(f))
    with a.page_comparisons.open(encoding='utf8',newline='') as f: pages=list(csv.DictReader(f))
    groups=defaultdict(list)
    for r in pairs:
        groups[(r['manuscript'],r['folio'])].append(r)
    overview=[]
    for p in pages:
        if p.get('status')!='compared':continue
        key=(p['manuscript'],p['folio'])
        v=groups[key];poor=sum(float(r['polygon_iou'])<.5 for r in v)
        overview.append((poor,int(p.get('unmatched_raw_lines') or 0),int(p.get('unmatched_validation_lines') or 0),p,v))
    overview.sort(key=lambda x:(x[0],x[1],x[2]),reverse=True)
    rows=[]
    for poor,ur,uv,page,pairs_for_page in overview:
        sorted_pairs=sorted(pairs_for_page,key=lambda r:float(r['polygon_iou']))
        pieces=''.join('<tr><td>'+html.escape(q['validation_line'] or '')+'</td><td>'+
                       html.escape(q['raw_line'] or '')+'</td><td>'+
                       html.escape(q['polygon_iou'])+'</td><td>'+
                       html.escape(q['symmetric_difference_pixels'])+'</td></tr>' for q in sorted_pairs)
        rows.append('<details><summary><b>'+html.escape(page['manuscript'])+'</b> — '+
                    html.escape(page['folio'])+' | major: '+str(poor)+' | unmatched raw: '+str(ur)+
                    ' | unmatched validation: '+str(uv)+'</summary><table><thead><tr><th>Validation ID</th><th>Raw ID</th><th>IoU</th><th>Difference pixels</th></tr></thead>'+
                    '<tbody>'+pieces+'</tbody></table></details>')
    content='''<!doctype html><html lang="en"><meta charset="utf-8"><title>Sinai polygon review priorities</title>
<style>body{font:15px system-ui,sans-serif;margin:2em auto;max-width:1150px;line-height:1.5}
details{border:1px solid #ccc;border-radius:8px;margin:8px 0;padding:10px}summary{cursor:pointer}
table{border-collapse:collapse;width:100%;margin-top:10px}td,th{padding:5px;border-bottom:1px solid #ddd;text-align:left}
td{font-family:monospace}th{font-family:system-ui} </style>
<h1>Sinai polygon review priorities</h1>
<p>This report contains <strong>candidate spatial matches</strong>, not verified correction labels.
Low IoU does not establish which polygon is better. Compare images before accepting any edit.</p>'''+''.join(rows)+'</html>'
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(content,encoding='utf8')
    print('Wrote',a.output,'pages:',len(overview))
if __name__=='__main__':main()
