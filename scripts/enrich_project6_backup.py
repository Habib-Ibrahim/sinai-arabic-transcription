#!/usr/bin/env python3
"""Append metadata sidecars to a verified Project 6 PAGE XML backup.

Invoke through manage.py shell in the running server's environment.
Does not modify exported ZIPs or existing manifest.jsonl.
"""
import argparse,csv,hashlib,json,zipfile
from pathlib import Path
from django.apps import apps

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--project-id',type=int,required=True)
    p.add_argument('--backup-dir',type=Path,required=True)
    a=p.parse_args()
    Project=apps.get_model('core','Project')
    Document=apps.get_model('core','Document')
    Part=apps.get_model('core','DocumentPart')
    project=Project.objects.get(pk=a.project_id)
    if project.pk!=6 or project.name!='Sinai All Manuscripts HTR':
        raise SystemExit('Incorrect project; refusing operation')
    manifest=a.backup_dir/'manifest.jsonl'
    records=[json.loads(s) for s in manifest.read_text().splitlines() if s.strip()]
    byid={x['document_id']:x for x in records}
    if len(records)!=594 or len(byid)!=594 or sum(x['page_count'] for x in records)!=247257:
        raise SystemExit('Backup manifest totals unexpected; not creating metadata')
    doc_rows=[];page_rows=[]
    for doc in Document.objects.filter(project_id=6).order_by('pk').iterator(chunk_size=50):
        r=byid.get(doc.pk)
        if r is None:raise SystemExit(f'Missing doc {doc.pk}')
        parts=list(Part.objects.filter(document_id=doc.pk).order_by('pk').only('id','name','order','image','original_filename'))
        if len(parts)!=r['page_count']:raise SystemExit(f'Page count mismatch for {doc.pk}')
        archive=a.backup_dir/r['archive']
        if not archive.is_file():raise SystemExit(f'Missing archive {archive}')
        with zipfile.ZipFile(archive) as z:
            xml={name for name in z.namelist() if name.lower().endswith('.xml') and Path(name).name.lower()!='mets.xml'}
        names=[Path(part.filename).stem+'.xml' for part in parts]
        if len(names)!=len(set(names)) or set(names)!=xml:
            raise SystemExit(f'Filename mismatch / duplicate in document {doc.pk}: DB vs native export')
        doc_rows.append({'project_id':6,'document_id':doc.pk,'shelfmark':doc.name,'page_count':len(parts),'archive':r['archive'],'sha256':r['sha256']})
        for part,xname in zip(parts,names):
            page_rows.append({'document_id':doc.pk,'shelfmark':doc.name,'part_id':part.pk,
                'part_name':part.name,'part_order':part.order,
                'image_filename':part.filename,'xml_member':xname,'archive':r['archive']})
    if len(doc_rows)!=594 or len(page_rows)!=247257:raise SystemExit('Final count mismatch')
    for name,rows in [('document_metadata.csv',doc_rows),('page_metadata.csv',page_rows)]:
        path=a.backup_dir/name
        if path.exists():raise SystemExit(f'Refusing overwrite: {path}')
        tmp=path.with_suffix('.csv.tmp')
        with tmp.open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        tmp.replace(path)
        print(f'CREATED {path}: {len(rows)} records',flush=True)
    print('Original XML ZIPs and original manifest unchanged.')

if __name__=='__main__':main()
