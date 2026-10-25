#!/usr/bin/env python3
"""Compare validation PAGE XML against verified live Project-6 PAGE XML ZIPs.

Validation archives are from ANOTHER eScriptorium project, so document IDs
cannot be used as cross-project identifiers. Resolve by folio filename, page
dimensions, and polygon geometry, and flag ambiguous matches explicitly.
"""
import argparse,csv,io,json,re,zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

def get_page(raw):
    root=ET.fromstring(raw)
    page=next((e for e in root.iter() if e.tag.rsplit('}',1)[-1]=='Page'),None)
    if page is None:raise ValueError('no Page')
    shape=(page.get('imageWidth'),page.get('imageHeight'))
    lines={}
    for line in root.iter():
        if line.tag.rsplit('}',1)[-1]!='TextLine':continue
        coords=next((c.get('points') for c in line if c.tag.rsplit('}',1)[-1]=='Coords'),None)
        if coords:
            lines[line.get('id')]=tuple(tuple(map(int,xy.split(','))) for xy in coords.split())
    return shape,lines

def bbox(pts):
    x=[p[0] for p in pts];y=[p[1] for p in pts]
    return min(x),min(y),max(x),max(y)

def similarity(a,b):
    if not a or not b:return 0.
    # source project line IDs may differ; measure best line bbox agreement,
    # with a one-to-one constraint to avoid duplicate matching.
    aa=[bbox(p) for p in a.values()]
    bb=[bbox(p) for p in b.values()]
    matches=[]
    for i,v in enumerate(aa):
        for j,w in enumerate(bb):
            dist=sum(abs(x-y) for x,y in zip(v,w))
            scale=max(20,(v[2]-v[0]+v[3]-v[1]+w[2]-w[0]+w[3]-w[1])/4)
            score=max(0,1-dist/(scale*2))
            if score>0.5:matches.append((score,i,j))
    useda=set();usedb=set();total=0
    for score,i,j in sorted(matches,reverse=True):
        if i in useda or j in usedb:continue
        useda.add(i);usedb.add(j);total+=score
    return round(2*total/(len(aa)+len(bb)),5)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('validation_zip',type=Path)
    ap.add_argument('backup_dir',type=Path)
    ap.add_argument('out',type=Path)
    a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    # Index PAGE XML by casefolded folio filename; ZIP contains verified raw XML.
    index=defaultdict(list)
    for archive in sorted(a.backup_dir.glob('document_*.zip')):
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                if member.lower().endswith('.xml') and Path(member).name.lower()!='mets.xml':
                    index[Path(member).name.casefold()].append((archive,member))
    with zipfile.ZipFile(a.validation_zip) as outer:
        validation=defaultdict(list)
        for entry in outer.namelist():
            if not re.search(r'export_doc\d+_sinai_\d+_pagexml_\d+\.zip$',entry,re.I):continue
            m=re.search(r'export_doc\d+_(sinai_\d+)_pagexml_',entry,re.I)
            if not m:continue
            validation[m.group(1).lower()].append(entry)
        rows=[];details=[]
        for ms in sorted(validation):
            # Any export suffices geometrically. Use lexicographically first,
            # and report which one was actually selected.
            chosen=sorted(validation[ms])[0]
            with zipfile.ZipFile(io.BytesIO(outer.read(chosen))) as z:
                for page_member in z.namelist():
                    if not page_member.lower().endswith('.xml') or Path(page_member).name.lower()=='mets.xml':continue
                    try:shape,lines=get_page(z.read(page_member))
                    except (ET.ParseError,ValueError):continue
                    candidates=[]
                    for arc,part in index.get(Path(page_member).name.casefold(),[]):
                        try:
                            with zipfile.ZipFile(arc) as rz:
                                rawshape,rawlines=get_page(rz.read(part))
                        except (ET.ParseError,ValueError,zipfile.BadZipFile):
                            continue
                        if shape!=rawshape:continue
                        score=similarity(lines,rawlines)
                        candidates.append((score,arc,part,rawlines))
                    candidates.sort(key=lambda c:c[0],reverse=True)
                    top=candidates[0] if candidates else None
                    runnerup=candidates[1][0] if len(candidates)>1 else None
                    # Conservative: do not assert a match on a near tie.
                    accepted=bool(top and top[0]>=0.7 and (runnerup is None or top[0]-runnerup>=0.04))
                    rawlines=top[3] if accepted else {}
                    same_ids=set(lines)&set(rawlines)
                    polygons_equal=sum(lines[k]==rawlines[k] for k in same_ids)
                    changed_ids=len(same_ids)-polygons_equal
                    # Line IDs may differ between projects. "changed IDs" only
                    # reports the same-ID subset; it is not a full change count.
                    row=dict(manuscript=ms,folio=page_member,validation_export=chosen,
                             project6_zip=top[1].name if accepted else '',
                             project6_page=top[2] if accepted else '',
                             match_score=top[0] if top else '',
                             next_best_score=runnerup if runnerup is not None else '',
                             status='matched' if accepted else 'ambiguous_or_missing',
                             validation_lines=len(lines),raw_lines=len(rawlines) if accepted else '',
                             identical_line_ids=polygons_equal if accepted else '',
                             changed_same_id_polygons=changed_ids if accepted else '',
                             matched_line_ids=len(same_ids) if accepted else '')
                    rows.append(row)
                    details.append({k:v for k,v in row.items() if k not in ('validation_export',)})
    with (a.out/'matches.csv').open('w',newline='',encoding='utf8') as f:
        columns=list(rows[0]) if rows else ['manuscript','folio','status']
        writer=csv.DictWriter(f,fieldnames=columns)
        writer.writeheader();writer.writerows(rows)
    counts=dict(validation_pages=len(rows),matched=sum(r['status']=='matched' for r in rows),
                unresolved=sum(r['status']!='matched' for r in rows))
    (a.out/'summary.json').write_text(json.dumps(counts,indent=2))
    print(json.dumps(counts,indent=2))
    print('Output:',a.out/'matches.csv')
    print('WARNING: Similarity is heuristic; verify each proposed match visually.')
    print('Same-ID geometry changes exclude renamed, split and merged lines.')

if __name__=='__main__':main()
