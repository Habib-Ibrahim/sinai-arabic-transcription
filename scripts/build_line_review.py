#!/usr/bin/env python3
"""Create a local, self-contained line-review gallery from a v3 proposal report."""
import argparse
import base64
import html
import io
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import cv2
import numpy as np
from PIL import Image, ImageOps

def tag(element):
    return element.tag.rsplit("}", 1)[-1]

def lines(path):
    root = ET.parse(path).getroot()
    result = {}
    for line in root.iter():
        if tag(line) != "TextLine":
            continue
        coords = next((c for c in line if tag(c) == "Coords"), None)
        if coords is None or not coords.get("points"):
            continue
        pts = np.array([tuple(map(int, p.split(","))) for p in coords.get("points").split()], dtype=np.int32)
        equiv = next((c for c in line if tag(c) == "TextEquiv"), None)
        unicode = next((c for c in equiv if tag(c) == "Unicode"), None) if equiv is not None else None
        result[line.get("id")] = (pts, unicode.text if unicode is not None else "")
    return result

def encoded_crop(rgb, oldpts, newpts, mode):
    h, w = rgb.shape[:2]
    x = np.concatenate([oldpts[:, 0], newpts[:, 0]])
    y = np.concatenate([oldpts[:, 1], newpts[:, 1]])
    x0, x1 = max(0, int(x.min())-35), min(w, int(x.max())+36)
    y0, y1 = max(0, int(y.min())-35), min(h, int(y.max())+36)
    image = rgb[y0:y1, x0:x1].copy()
    oldmask = np.zeros(image.shape[:2], np.uint8)
    newmask = np.zeros_like(oldmask)
    cv2.fillPoly(oldmask, [oldpts - [x0, y0]], 1)
    cv2.fillPoly(newmask, [newpts - [x0, y0]], 1)
    if mode == "new":
        delta = (newmask > 0) & (oldmask == 0)
        image[delta] = (0.45*image[delta] + 0.55*np.array([255, 40, 30])).astype(np.uint8)
    contour = newmask if mode == "new" else oldmask
    edges = cv2.Canny(contour*255, 100, 200) > 0
    image[edges] = (0, 190, 70) if mode == "new" else (30, 95, 240)
    pil = Image.fromarray(image)
    buffer = io.BytesIO()
    pil.save(buffer, format="PNG")
    return "data:image/png;base64,"+base64.b64encode(buffer.getvalue()).decode()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    entries = []
    for page in report["pages"]:
        old = lines(page["source_xml"])
        new = lines(page["proposed_xml"])
        with Image.open(page["source_image"]) as im:
            rgb = np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
        for proposal in page.get("line_proposals", []):
            if proposal["status"] != "candidate_review_required":
                continue
            lid = proposal["line_id"]
            if lid not in old or lid not in new:
                continue
            oldpts, transcription = old[lid]
            newpts, _ = new[lid]
            entries.append({
                "document_id": str(page["document_id"]), "page": page["page"],
                "line_id": lid, "transcription": transcription,
                "added_pixels": proposal.get("added_polygon_pixels", 0),
                "components": proposal.get("components", []),
                "original": encoded_crop(rgb, oldpts, newpts, "old"),
                "proposed": encoded_crop(rgb, oldpts, newpts, "new")
            })
    payload = json.dumps(entries, ensure_ascii=False).replace("</", "<\\/")
    markup = """<!doctype html><html lang="en"><meta charset="utf-8">
<title>Sinai HTR — line correction review</title>
<style>
body{font:15px system-ui;background:#f7f6f3;color:#242424;max-width:1450px;margin:auto;padding:22px}
header{position:sticky;top:0;background:#f7f6f3;padding:10px;z-index:2;border-bottom:1px solid #ccc}
article{background:white;border:1px solid #ddd;padding:18px;margin:20px 0;border-radius:12px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
img{width:100%;image-rendering:auto;max-width:100%;object-fit:contain;background:#ddd}
figure{margin:0;overflow:auto}figcaption{font-weight:600;margin-bottom:7px}
.transcription{direction:rtl;text-align:right;font:21px serif}
button,select{padding:7px;font:inherit}small{color:#555}
@media(max-width:700px){.pair{grid-template-columns:1fr}}
</style><header><h2>Sinai HTR — line-level review</h2>
<p>Blue = original boundary. Green = candidate boundary. Red = newly included area. Zoom your browser to inspect pixels.</p>
<p><button id="export">Download decisions JSON</button> <span id="count"></span></p>
</header><main id="items"></main><script>
const entries=DATA_HERE;
const status={};
const decisions=["pending","accept","reject"];
const labels={"pending":"Unreviewed","accept":"Accept (verified recovery)","reject":"Reject"};
const reasons=["","correct_recovery","unnecessary_expansion","incorrect_line_assignment","unclear"];
const root=document.getElementById("items");
function counter(){let n=Object.values(status).filter(d=>d.decision!=="pending").length;document.getElementById("count").textContent=n+"/"+entries.length+" reviewed";}
entries.forEach((e,i)=>{
const key=e.document_id+"|"+e.page+"|"+e.line_id;
status[key]={document_id:e.document_id,page:e.page,line_id:e.line_id,decision:"pending",reason:""};
const card=document.createElement("article");
card.innerHTML='<h3></h3><small></small><div class="pair"><figure><figcaption>Original</figcaption><img></figure><figure><figcaption>Proposed (red = added)</figcaption><img></figure></div><p class="transcription"></p><label>Decision <select class="decision"></select></label> <label>Reason <select class="reason"></select></label>';
card.querySelector("h3").textContent=e.document_id+" — "+e.page+" — "+e.line_id;
card.querySelector("small").textContent=e.added_pixels+" added pixels; "+e.components.length+" candidate components";
const images=card.querySelectorAll("img"); images[0].src=e.original;images[1].src=e.proposed;
card.querySelector(".transcription").textContent=e.transcription||"(No line transcription)";
const ds=card.querySelector(".decision"),rs=card.querySelector(".reason");
decisions.forEach(v=>ds.add(new Option(labels[v],v)));
reasons.forEach(v=>rs.add(new Option(v||"— select reason —",v)));
ds.onchange=()=>{status[key].decision=ds.value;counter();};
rs.onchange=()=>{status[key].reason=rs.value;counter();};
root.appendChild(card);
});
document.getElementById("export").onclick=()=>{
const blob=new Blob([JSON.stringify({format:"sinai-htr-review-v1",decisions:Object.values(status)},null,2)],{type:"application/json"});
const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="sinai_review_decisions.json";a.click();URL.revokeObjectURL(a.href);
};counter();
</script></html>"""
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markup.replace("DATA_HERE", payload), encoding="utf-8")
    print(f"Wrote {len(entries)} candidate lines: {args.output}")
    print("Review choices are in memory until you download decisions JSON; no automatic acceptance.")

if __name__ == "__main__":
    main()
