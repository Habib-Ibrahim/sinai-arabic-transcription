#!/usr/bin/env python3
"""Match validation PAGE XML to Project 6 using shelfmark + normalized folio.

Metadata from enrich_project6_backup.py is required. A positive identity match
does not depend on polygon similarity. Report ambiguity, never guess.
"""
import argparse,csv,io,json,re,zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

def shelfmark(s):
    s=s.casefold()
    m=re.search(r'sinai[_\s.-]*(?:ar(?:abic)?[_\s.-]*)?(\d+)',s)
    if m:return 'sinai_'+str(int(m.group(1)))
    return None

def folio(s):
    n=Path(s).stem.casefold().strip()
    m=re.search(r'0*(\d+)\s*([rv])$',n)
    return str(int(m.group(1)))+m.group(2) if m else n

def parse(raw):
    root=ET.fromstring(raw)
    page=next((e for e in root.iter() if e.tag.rsplit('}',1)[-1]=='Page'),None)
    if page is None:raise ValueError('missing PAGE')
    lines={}
    for e in root.iter():
        if e.tag.rsplit('}',1)[-1]!='TextLine':continue
        co=next((x.get('points') for x in e if x.tag.rsplit('}',1)[-1]=='Coords'),None)
        if co:lines[e.get('id')]=co
    return (page.get('imageWidth'),page.get('imageHeight')),lines

def main():
    p=argparse.ArgumentParser()
    p.add_argument('validation_zip',type=Path)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    index=defaultdict(list)
    with (a.backup_dir/'page_metadata.csv').open(encoding='utf8',newline='') as f:
        for row in csv.DictReader(f):
            ms=shelfmark(row['shelfmark'])
            if ms:index[(ms,folio(row['image_filename']))].append(row)
    result=[]; cache={}
    with zipfile.ZipFile(a.validation_zip) as outer:
        exports=defaultdict(list)
        for path in outer.namelist():
            m=re.search(r'export_doc\d+_(sinai_\d+)_pagexml_\d+\.zip$',path,re.I)
            if m:exports['sinai_'+str(int(m.group(1).split('_')[1]))].append(path)
        for ms,ziplist in sorted(exports.items()):
            chosen=sorted(ziplist)[0]
            with zipfile.ZipFile(io.BytesIO(outer.read(chosen))) as z:
                for member in z.namelist():
                    if not member.lower().endswith('.xml') or Path(member).name.lower()=='mets.xml':continue
                    key=(ms,folio(member))
                    candidates=index.get(key,[])
                    row={'manuscript':ms,'validation_folio':member,
                         'normalized_folio':key[1],'validation_export':chosen,
                         'candidate_count':len(candidates),'status':'',
                         'document_id':'','shelfmark':'','archive':'','xml_member':'',
                         'dimension_match':'','validation_lines':'','raw_lines':'',
                         'same_id_lines':'','same_id_changed_polygons':''}
                    try:vshape,vlines=parse(z.read(member))
                    except (ET.ParseError,ValueError) as exc:
                        row['status']='invalid_validation_xml';result.append(row);continue
                    row['validation_lines']=len(vlines)
                    if len(candidates)==0:row['status']='not_found'
                    elif len(candidates)>1:row['status']='ambiguous'
                    else:
                        cand=candidates[0]
                        archive=cand['archive']
                        if archive not in cache:cache[archive]=zipfile.ZipFile(a.backup_dir/archive)
                        try:rshape,rlines=parse(cache[archive].read(cand['xml_member']))
                        except (ET.ParseError,ValueError,KeyError):
                            row['status']='invalid_raw_xml';result.append(row);continue
                        row.update(document_id=cand['document_id'],shelfmark=cand['shelfmark'],
                                   archive=archive,xml_member=cand['xml_member'],
                                   dimension_match=vshape==rshape,raw_lines=len(rlines))
                        shared=set(vlines)&set(rlines)
                        row['same_id_lines']=len(shared)
                        row['same_id_changed_polygons']=sum(vlines[x]!=rlines[x] for x in shared)
                        row['status']='matched' if vshape==rshape else 'dimension_mismatch'
                    result.append(row)
    for z in cache.values():z.close()
    with (a.out/'identity_matches.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(result[0]));w.writeheader();w.writerows(result)
    counts={'validation_pages':len(result),'by_status':{s:sum(r['status']==s for r in result) for s in sorted({r['status'] for r in result})}}
    (a.out/'summary.json').write_text(json.dumps(counts,indent=2))
    print(json.dumps(counts,indent=2))
    print('No polygon-based rejection. Matched identities require equal dimensions.')
    print('Same-ID polygon counts are incomplete when line identifiers differ.')

if __name__=='__main__':main()
