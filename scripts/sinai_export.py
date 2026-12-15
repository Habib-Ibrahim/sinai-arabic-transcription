"""Read-only, per-document Sinai snapshot. Run via sinai-live.sh inside eScriptorium."""
import csv
import hashlib
import io
import json
import os
import shutil
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15"
Q = "{"+NS+"}"
PILOT = {2,16,17,20,44,45,46,47,66,407,647}
FIELDS = "part_id order image width height regions lines masks baselines filename sha256".split()

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def point_string(points):
    out=[]
    for x,y in points:
        if int(x)!=x or int(y)!=y:
            raise ValueError("Non-integer coordinate requires review")
        out.append(f"{int(x)},{int(y)}")
    return " ".join(out)

def page_xml(image,w,h,regions,lines,stamp):
    """Use DB keys in XML IDs. Preserve polygon sequences and leave absent contours absent."""
    if not image or Path(image).name!=image or "\\" in image or min(w,h)<1:
        raise ValueError("Check image name and dimensions")
    root=ET.Element("PcGts",xmlns=NS)
    meta=ET.SubElement(root,"Metadata")
    for key,value in (("Creator","Sinai Arabic Transcription / eScriptorium"),("Created",stamp),("LastChange",stamp)):
        ET.SubElement(meta,key).text=value
    page=ET.SubElement(root,"Page",imageFilename=image,imageWidth=str(w),imageHeight=str(h))
    containers={}
    for rid,polygon in regions:
        if rid in containers:
            raise ValueError(f"Duplicate region {rid}")
        reg=ET.SubElement(page,"TextRegion",id=f"region_{rid}")
        containers[rid]=reg
        if polygon:
            ET.SubElement(reg,"Coords",points=point_string(polygon))
    for lid,rid,mask,baseline in lines:
        if rid is None and None not in containers:
            containers[None]=ET.SubElement(page,"TextRegion",id="unassigned")
        if rid not in containers:
            raise ValueError(f"Unknown region {rid} for line {lid}")
        line=ET.SubElement(containers[rid],"TextLine",id=f"line_{lid}")
        if mask:
            ET.SubElement(line,"Coords",points=point_string(mask))
        if baseline:
            ET.SubElement(line,"Baseline",points=point_string(baseline))
    xml=ET.tostring(root, encoding="utf-8",xml_declaration=True)
    parsed=ET.fromstring(xml)
    checklines={t.get("id"):t for t in parsed.iter(Q+"TextLine")}
    if len(checklines)!=len(lines):
        raise ValueError("Duplicate or missing line")
    for lid,rid,mask,baseline in lines:
        line=checklines[f"line_{lid}"]
        for tag,pts in (("Coords",mask),("Baseline",baseline)):
            item=line.find(Q+tag)
            if (None if item is None else item.get("points"))!=(point_string(pts) if pts else None):
                raise ValueError(f"Geometry mismatch {lid}")
    return xml

def pack(path,rows,expected,stamp):
    """Write an independent zip and index. No source images or transcription fields."""
    idx=io.StringIO()
    writer=csv.writer(idx,lineterminator="\n")
    writer.writerow(FIELDS)
    counts=dict(pages=0,segmented=0,lines=0,masks=0,baselines=0,region_only=0)
    with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for pid,order,image,w,h,regions,lines in rows:
            filename=sha=""
            masks=sum(bool(r[2]) for r in lines)
            baselines=sum(bool(r[3]) for r in lines)
            if lines or regions:
                xml=page_xml(image,w,h,regions,lines,stamp)
                filename=f"page/{pid}.xml"
                sha=hashlib.sha256(xml).hexdigest()
                z.writestr(filename,xml)
            writer.writerow([pid,order,image,w,h,len(regions),len(lines),masks,baselines,filename,sha])
            counts["pages"]+=1
            counts["segmented"]+=bool(lines)
            counts["region_only"]+=bool(regions and not lines)
            counts["lines"]+=len(lines)
            counts["masks"]+=masks
            counts["baselines"]+=baselines
        for k in ("pages","segmented","lines"):
            if counts[k]!=expected[k]:
                raise ValueError(f"Document {expected['doc']} changed since inventory: {k}")
        z.writestr("pages.csv",idx.getvalue())
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("ZIP verification failed")
    return counts

def read_document(doc):
    from core.models import DocumentPart, Line, Block
    parts=DocumentPart.objects.filter(document_id=doc).order_by("order","pk")
    parts=parts.only("order","image","original_filename","document","name")
    for batch_start in range(0,parts.count(),40):
        chunk=list(parts[batch_start:batch_start+40])
        ids=[p.pk for p in chunk]
        regions=defaultdict(list)
        lines=defaultdict(list)
        blocks=Block.objects.filter(document_part_id__in=ids).order_by("document_part_id","order","pk")
        for part,rid,polygon in blocks.values_list("document_part_id","pk","box"):
            regions[part].append((rid,polygon))
        qs=Line.objects.filter(document_part_id__in=ids).order_by("document_part_id","order","pk")
        for part,lid,rid,mask,baseline in qs.values_list("document_part_id","pk","block_id","mask","baseline"):
            lines[part].append((lid,rid,mask,baseline))
        for p in chunk:
            w=h=None
            if regions[p.pk] or lines[p.pk]:
                w,h=p.image.width,p.image.height
            image=Path(p.filename or p.image.name).name
            yield p.pk,p.order,image,w,h,regions[p.pk],lines[p.pk]

def export(docs,out,mode):
    from django.db import transaction, connection
    root=out/mode
    root.mkdir(exist_ok=True)
    if mode=="pilot":
        docs=[d for d in docs if d["doc"] in PILOT]
        if {d["doc"] for d in docs}!=PILOT:
            raise RuntimeError("Pilot document list changed. Check documents.csv.")
    docs=sorted(docs,key=lambda d:(d["doc"] not in PILOT,d["doc"]))
    summary=[]
    failed=[]
    for i,d in enumerate(docs,1):
        pk=d["doc"]
        base=root/d["group"]
        base.mkdir(exist_ok=True)
        dst=base/f"doc-{pk:04}.zip"
        info=dst.with_suffix(".json")
        if dst.exists() and info.exists():
            old=json.loads(info.read_text(encoding="utf-8"))
            if old["source"]==d and old["sha256"]==digest(dst):
                summary.append(old)
                print("Verified saved snapshot",pk,flush=True)
                continue
            raise RuntimeError(f"Snapshot changed for {pk}. Use a fresh SINAI_OUT directory.")
        if dst.exists() or info.exists():
            raise RuntimeError(f"Partial snapshot for {pk}. Inspect {base}.")
        if shutil.disk_usage(root).free < 2*1024**3:
            raise RuntimeError("Insufficient free space on the output volume")
        stamp=datetime.now(timezone.utc).isoformat(timespec="seconds")
        print(f"[{i}/{len(docs)}] {pk} {d['title']}",flush=True)
        tmp=dst.with_suffix(f".{os.getpid()}.part")
        try:
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                counts=pack(tmp,read_document(pk),d,stamp)
            entry=dict(source=d,counts=counts,created=stamp,sha256=digest(tmp),file=dst.relative_to(root).as_posix())
            tmp.replace(dst)
            info.write_text(json.dumps(entry,indent=2,ensure_ascii=False),encoding="utf-8")
            summary.append(entry)
            print(counts,flush=True)
        except Exception as exc:
            failed.append(dict(doc=pk,error=str(exc)))
            print("Check document",pk,str(exc),flush=True)
            if mode=="pilot" or len(failed)>=3:
                raise
    if failed:
        (root/"errors.json").write_text(json.dumps(failed,indent=2),encoding="utf-8")
        raise RuntimeError("Incomplete export. See errors.json.")
    (root/"complete.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    print("Verified",len(summary),"document packages in",root,flush=True)
