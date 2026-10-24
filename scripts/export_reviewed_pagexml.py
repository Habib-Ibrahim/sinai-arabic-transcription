#!/usr/bin/env python3
"""Apply explicitly accepted line polygons from a reviewed v3 proposal report.

Fail-closed: check source/proposed hashes, unique decision keys, and per-line IDs.
Never overwrites inputs, and does not change Unicode transcription.
"""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

def local(tag):
    return tag.rsplit("}",1)[-1]

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def regions(path):
    root = ET.parse(path)
    records = {}
    for line in root.iter():
        if local(line.tag) != "TextLine":
            continue
        lid = line.get("id")
        coords = next((x for x in line if local(x.tag) == "Coords"), None)
        if lid and coords is not None:
            if lid in records:
                raise ValueError(f"Duplicated TextLine ID: {lid}")
            records[lid] = coords
    return root, records

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("report",type=Path)
    ap.add_argument("decisions",type=Path)
    ap.add_argument("output",type=Path)
    args=ap.parse_args()
    report=json.loads(args.report.read_text(encoding="utf-8"))
    reviewed=json.loads(args.decisions.read_text(encoding="utf-8"))
    if reviewed.get("format")!="sinai-htr-review-v1":
        ap.error("Unknown review format")
    decisions={}
    for item in reviewed["decisions"]:
        key=(str(item["document_id"]),item["page"],item["line_id"])
        if key in decisions:
            ap.error(f"Duplicate decision: {key}")
        if item["decision"] not in ("accept","reject","pending"):
            ap.error(f"Invalid decision: {key}")
        if item["decision"]=="accept" and item.get("reason")!="correct_recovery":
            ap.error(f"Accepted line requires reason=correct_recovery: {key}")
        decisions[key]=item
    staged=[]
    matched=set()
    for page in report["pages"]:
        doc=str(page["document_id"])
        filename=page["page"]
        src=Path(page["source_xml"])
        proposal=Path(page["proposed_xml"])
        if sha(src)!=page["source_xml_sha256"]:
            ap.error(f"Source XML hash changed: {src}")
        tree, orig=regions(src)
        _, candidates=regions(proposal)
        selected=0
        for line in page.get("line_proposals",[]):
            if line.get("status")!="candidate_review_required":
                continue
            lid=line["line_id"]
            key=(doc,filename,lid)
            if key not in decisions:
                ap.error(f"Missing review decision: {key}")
            matched.add(key)
            if decisions[key]["decision"]!="accept":
                continue
            if lid not in orig or lid not in candidates:
                ap.error(f"Missing line in original/candidate XML: {key}")
            orig[lid].set("points",candidates[lid].get("points"))
            selected+=1
        staged.append((doc,filename,tree,selected,sha(src),sha(proposal)))
    extra=set(decisions)-matched
    if extra:
        ap.error(f"Decisions not present in proposal report: {sorted(extra)[:3]}")
    args.output.mkdir(parents=True, exist_ok=True)
    provenance=[]
    for doc,filename,tree,count,oldhash,newhash in staged:
        outfile=args.output/f"doc{doc}_{Path(filename).stem}.xml"
        if outfile.exists():
            ap.error(f"Will not overwrite existing reviewed XML: {outfile}")
        tree.write(outfile,encoding="utf-8",xml_declaration=True)
        provenance.append({"document_id":doc,"page":filename,"reviewed_xml":str(outfile),
                           "accepted_line_count":count,"source_xml_sha256":oldhash,
                           "proposed_xml_sha256":newhash})
    (args.output/"provenance.json").write_text(json.dumps(provenance,indent=2),encoding="utf-8")
    print(f"Exported {len(staged)} PAGE XML documents; accepted {sum(x[3] for x in staged)} line proposals. Source files unchanged.")

if __name__=="__main__":
    main()
