#!/usr/bin/env python3
"""Create a reproducible manuscript-spread 20 x 50 PAGE XML pilot manifest.

Select documents with >=50 PAGE XML pages; spread choices across numeric
document IDs, then sample evenly across each document's folio order.
No files or database records are modified.
"""
import argparse,csv,json,zipfile
from pathlib import Path

def pages(z):
    return [n for n in z.namelist() if n.lower().endswith('.xml')
            and Path(n).name.lower()!='mets.xml'
            and not Path(n).is_absolute() and '..' not in Path(n).parts]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--documents',type=int,default=20)
    p.add_argument('--per-document',type=int,default=50)
    a=p.parse_args()
    if a.documents<1 or a.per_document<1:p.error('positive sample sizes required')
    eligible=[]
    for zpath in a.backup.glob('document_*.zip'):
        try:
            did=int(zpath.stem.split('_')[-1])
            with zipfile.ZipFile(zpath) as z:members=pages(z)
            if len(members)>=a.per_document:eligible.append((did,zpath.name,members))
        except (ValueError,zipfile.BadZipFile):continue
    eligible.sort(key=lambda x:x[0])
    if len(eligible)<a.documents:p.error(f'Only {len(eligible)} eligible documents')
    selected=[eligible[(i*(len(eligible)-1))//(a.documents-1)] for i in range(a.documents)] if a.documents>1 else [eligible[len(eligible)//2]]
    selected=list(dict((x[0],x) for x in selected).values())
    if len(selected)!=a.documents:p.error('Cannot select distinct documents')
    rows=[]
    for did,archive,members in selected:
        for i in range(a.per_document):
            idx=(i*(len(members)-1))//(a.per_document-1) if a.per_document>1 else len(members)//2
            rows.append(dict(document_id=did,source_archive=archive,member=members[idx]))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    if a.output.exists():p.error('Output already exists; refuse overwrite')
    with a.output.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['document_id','source_archive','member']);w.writeheader();w.writerows(rows)
    print(json.dumps(dict(documents=len(selected),pages=len(rows),ids=[x[0] for x in selected],manifest=str(a.output)),indent=2))
if __name__=='__main__':main()
