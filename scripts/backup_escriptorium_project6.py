#!/usr/bin/env python3
"""Run via eScriptorium's 'manage.py shell < THIS_FILE' with the server environment.

Export untouched current PAGE XML for every Document in Project 6 using the
installed eScriptorium PageXMLExporter. The backup is append-only/resumable.
Requires --project-id 6; no database writes or segmentation edits are made.
"""
import argparse
import csv
import hashlib
import importlib
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model

def digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as stream:
        for b in iter(lambda:stream.read(2**20),b""):h.update(b)
    return h.hexdigest()

def check_zip(path,expected):
    with zipfile.ZipFile(path) as z:
        members=z.namelist()
        xml=[n for n in members if n.lower().endswith(".xml") and Path(n).name.lower()!="mets.xml"]
        if len(xml)!=expected:
            raise ValueError(f"archive has {len(xml)} PAGE XML entries, expected {expected}")
        if len(xml)!=len(set(xml)):raise ValueError("duplicate PAGE XML member names")
        if z.testzip() is not None:raise ValueError("ZIP CRC verification failed")
        # Native exporter writes PAGE XML plus METS, do not assume a filename order.
        from xml.etree import ElementTree as ET
        for name in xml:
            root=ET.fromstring(z.read(name))
            if not any(t.tag.rsplit("}",1)[-1]=="Page" for t in root.iter()):
                raise ValueError(f"{name} does not contain PAGE XML")
    return len(xml)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--project-id",type=int,required=True)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--user-id",required=True,type=int,help="eScriptorium user permitted to write export ZIPs")
    p.add_argument("--limit",type=int,default=0,help="Export at most N documents (pilot)")
    a=p.parse_args()
    Project=apps.get_model("core","Project")
    Document=apps.get_model("core","Document")
    DocumentPart=apps.get_model("core","DocumentPart")
    exporter=importlib.import_module("imports.export").PageXMLExporter
    project=Project.objects.get(pk=a.project_id)
    if a.project_id!=6 or project.name!="Sinai All Manuscripts HTR":
        raise SystemExit(f"Refusing to export unexpected project: {project.pk} {project.name}")
    user=get_user_model().objects.get(pk=a.user_id)
    if not callable(getattr(user,"get_document_store_path",None)):
        raise SystemExit("Selected user does not support native export storage")
    a.out.mkdir(parents=True,exist_ok=True)
    if not a.out.is_dir():raise SystemExit("Output is not a directory")
    output=a.out.resolve()
    docs=Document.objects.filter(project=project).order_by("pk")
    total_docs=docs.count()
    total_pages=DocumentPart.objects.filter(document__project=project).count()
    # Fresh export is not a transactional snapshot if online editing occurs.
    print(f"PROJECT {project.pk}: {total_docs} documents / {total_pages} pages",flush=True)
    print("NOTE: avoid editing this project during export; revalidate page totals after.",flush=True)
    manifest=output/"manifest.jsonl"
    completed={}
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            item=json.loads(line)
            completed[item["document_id"]]=item
    done=0;seen=0
    for doc in docs.iterator(chunk_size=50):
        doc_id=doc.pk
        page_pks=list(DocumentPart.objects.filter(document_id=doc_id).order_by("pk").values_list("pk",flat=True))
        archive=output/f"document_{doc_id}.zip"
        old=completed.get(doc_id)
        if old and archive.is_file() and old["page_count"]==len(page_pks) and old["sha256"]==digest(archive):
            check_zip(archive,len(page_pks))
            print(f"SKIP verified document {doc_id}: {len(page_pks)} pages",flush=True)
            continue
        if archive.exists():
            raise SystemExit(f"Archive {archive} exists but is not verified; refusing overwrite")
        if a.limit and done>=a.limit:break
        region_types=list(doc.block_types.values_list("name",flat=True))
        region_types.append("Orphan")
        messages=[]
        # Avoid silent skip behavior in XMLTemplateExporter.render.
        prev_strict=settings.EXPORT_STRICT
        settings.EXPORT_STRICT=True
        try:
            ex=exporter(
                part_pks=page_pks,
                region_types=region_types,
                include_images=False,
                include_characters=False,
                user=user,
                document=doc,
                report=messages,
                transcription=None,
            )
            ex.render()
        finally:
            settings.EXPORT_STRICT=prev_strict
        source=Path(ex.filepath)
        if not source.is_file():raise SystemExit(f"Exporter did not produce archive for {doc_id}")
        try:
            n=check_zip(source,len(page_pks))
            # Copy to a temporary filename on destination device before atomic rename
            with tempfile.NamedTemporaryFile(dir=output,prefix=f".document_{doc_id}.",suffix=".tmp",delete=False) as tmp:
                staged=Path(tmp.name)
                with source.open("rb") as rd:
                    shutil.copyfileobj(rd,tmp,length=2**20)
                tmp.flush();os.fsync(tmp.fileno())
            try:
                if digest(staged)!=digest(source):raise ValueError("copy checksum mismatch")
                os.rename(staged,archive)
            finally:
                if staged.exists():staged.unlink()
            entry=dict(project_id=a.project_id,document_id=doc_id,
                       page_count=n,part_pk_min=min(page_pks) if page_pks else None,
                       part_pk_max=max(page_pks) if page_pks else None,
                       archive=archive.name,sha256=digest(archive))
            with manifest.open("a",encoding="utf-8") as f:
                f.write(json.dumps(entry)+"\n")
                f.flush();os.fsync(f.fileno())
            done+=1;seen+=n
            print(f"OK doc {doc_id}: {n} pages ({done} exported this run)",flush=True)
        finally:
            # Native exports are generated in the user's document store.
            # Retain them (non-destructive). They can be cleaned separately after verification.
            pass
    print(f"FINISHED THIS RUN: {done} docs, {seen} pages. Project total: {total_docs} docs, {total_pages} pages.",flush=True)
    print("Important: compare full manifest to live DB before declaring COMPLETE.",flush=True)

if __name__=="__main__":
    main()
