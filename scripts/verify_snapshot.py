"""Verify live geometry packages without eScriptorium. Python 3.11+."""
from pathlib import Path
import argparse, csv, io, json, zipfile
from collections import Counter
from xml.etree import ElementTree as ET
from hashlib import sha256
from sinai_export import Q, digest, FIELDS

def check(ok,why):
    if not ok:
        raise ValueError(why)

def verify_package(root,record,strict=True):
    path=root/record["file"]
    source=record["source"]
    check(path.resolve().is_relative_to(root.resolve()),"Invalid path")
    check(digest(path)==record["sha256"],f"{path} hash mismatch")
    tally=Counter()
    with zipfile.ZipFile(path) as z:
        pageindex=csv.DictReader(io.StringIO(z.read("pages.csv").decode("utf-8")))
        check(pageindex.fieldnames==FIELDS,str(path))
        names=["pages.csv"]
        ids=set()
        for row in pageindex:
            pid=row["part_id"]
            check(pid.isdecimal() and pid not in ids, f"Repeated page ID {pid}")
            ids.add(pid)
            lines=int(row["lines"])
            regions=int(row["regions"])
            tally.update(dict(pages=1,segmented=int(lines>0),region_only=int(not lines and regions>0),
                              lines=lines,masks=int(row["masks"]),baselines=int(row["baselines"])))
            if not (regions or lines):
                check(not row["filename"] and not row["sha256"],pid)
                continue
            name=row["filename"]
            check(name==f"page/{pid}.xml",pid)
            names.append(name)
            if not strict:
                continue
            data=z.read(name)
            check(sha256(data).hexdigest()==row["sha256"],name)
            rootxml=ET.fromstring(data)
            check(rootxml.tag==Q+"PcGts",name)
            for tag in rootxml.iter():
                check(tag.tag in {Q+k for k in ("PcGts","Metadata","Creator","Created","LastChange","Page",
                          "TextRegion","TextLine","Coords","Baseline")},tag.tag)
                if tag.tag not in (Q+"Creator",Q+"Created",Q+"LastChange"):
                    check(not (tag.text or "").strip(),name)
            page,=rootxml.findall(Q+"Page")
            check(page.attrib=={"imageFilename":row["image"],"imageWidth":row["width"],
                                "imageHeight":row["height"]},name)
            textlines=list(page.iter(Q+"TextLine"))
            check(len(textlines)==lines and len({l.get("id") for l in textlines})==lines,name)
            for xmlkey,key in (("Coords","masks"),("Baseline","baselines")):
                check(sum(l.find(Q+xmlkey) is not None for l in textlines)==int(row[key]),name)
        check(sorted(z.namelist())==sorted(names),str(path))
    check(dict(tally)==record["counts"] or (not tally and not any(record["counts"].values())),str(path))
    for k in ("pages","segmented","lines"):
        check(tally[k]==source[k],f"{path}: {k}")
    return tally

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path,help="Directory containing complete.json and document subfolders")
    parser.add_argument("--partial",action="store_true",help="Verify completed documents while export is in progress")
    parser.add_argument("--quick",action="store_true",help="Check archive hashes, membership and indexes only")
    opt=parser.parse_args()
    root=opt.folder
    if opt.partial:
        records=[json.loads(p.read_bytes()) for p in sorted(root.glob("*/doc-*.json"))]
    else:
        records=json.loads((root/"complete.json").read_bytes())
        check(set(root.glob("*/*.zip"))=={root/r["file"] for r in records},"Unexpected or missing package")
    check(records and len({r["source"]["doc"] for r in records})==len(records),"No packages or duplicate documents")
    totals=Counter()
    for r in records:
        totals.update(verify_package(root,r,not opt.quick))
    print("Verified",len(records),"packages",dict(totals))
if __name__=="__main__":
    main()
