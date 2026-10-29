#!/usr/bin/env bash
set -euo pipefail

MEDIA="${1:-$HOME/escriptorium-local/data/media}"
OUTPUT="${2:-$HOME/sinai-arabic-htr/data/first_pages}"
[[ -d "$MEDIA" ]] || { echo "Missing media directory: $MEDIA" >&2; exit 1; }
mkdir -p "$OUTPUT"

python3 - "$MEDIA" "$OUTPUT" <<'PY'
import csv, hashlib, io, os, re, shutil, sys, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

media=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2]).resolve()
xmlout=out/'pagexml'; imgout=out/'images'
xmlout.mkdir(parents=True,exist_ok=True); imgout.mkdir(parents=True,exist_ok=True)
image_ext={'.jpg','.jpeg','.png','.tif','.tiff','.webp','.jp2'}

def natural(s):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)',str(s))]

def page_info(raw):
    try:
        root=ET.fromstring(raw)
        page=next((e for e in root.iter() if e.tag.rsplit('}',1)[-1]=='Page'),None)
        if page is None: return None
        lines=sum(e.tag.rsplit('}',1)[-1]=='TextLine' for e in root.iter())
        return (page.get('imageFilename',''),lines)
    except ET.ParseError: return None

def safe_id(name):
    name=re.sub(r'(?i)(?:_pagexml|_alto|_export|_\d{8,14})+$','',name)
    name=re.sub(r'[^a-zA-Z0-9_.-]+','_',name).strip('._')
    return name[:95] or 'document'

# Index images by filename only; never silently select an ambiguous match.
images={}
for folder,_,files in os.walk(media):
    for fn in files:
        p=Path(folder)/fn
        if p.suffix.lower() in image_ext:
            images.setdefault(fn.casefold(),[]).append(p)

rows=[]
archives=sorted((p for p in media.rglob('*.zip') if p.is_file()), key=lambda p:natural(p.name))
for archive in archives:
    try:
        with zipfile.ZipFile(archive) as z:
            members=[m for m in z.infolist() if not m.is_dir() and m.filename.lower().endswith('.xml') and not m.filename.startswith('__MACOSX/')]
            members.sort(key=lambda m:natural(m.filename))
            chosen=None
            for m in members:
                raw=z.read(m)
                details=page_info(raw)
                if details:
                    chosen=(m,raw,details);break
            if chosen is None:continue
            member,raw,(image_name,lines)=chosen
            ident=safe_id(archive.stem)+'_'+hashlib.sha256(str(archive).encode()).hexdigest()[:8]
            xp=xmlout/(ident+'.xml')
            xp.write_bytes(raw)
            candidates=[]
            if image_name:
                norm=Path(image_name.replace('\\','/')).name.casefold()
                candidates=images.get(norm,[])
                # Prefer an image embedded in the same archive if possible.
                matched=[m for m in z.infolist() if not m.is_dir() and Path(m.filename).name.casefold()==norm and Path(m.filename).suffix.lower() in image_ext]
                if len(matched)==1:
                    ip=imgout/(ident+Path(matched[0].filename).suffix.lower())
                    with z.open(matched[0]) as src,ip.open('wb') as dst:shutil.copyfileobj(src,dst)
                    status='archive_image'
                elif len(candidates)==1:
                    ip=imgout/(ident+candidates[0].suffix.lower())
                    shutil.copy2(candidates[0],ip)
                    status='local_image'
                elif len(candidates)>1:ip=None;status='ambiguous_image'
                else:ip=None;status='missing_image'
            else:ip=None;status='no_imageFilename'
            rows.append([ident,str(archive),member.filename,str(xp),str(ip) if ip else '',image_name,lines,status])
    except (zipfile.BadZipFile,OSError,RuntimeError) as exc:
        print(f'WARNING cannot inspect {archive}: {exc}',file=sys.stderr)

manifest=out/'manifest.csv'
with manifest.open('w',newline='',encoding='utf-8') as f:
    writer=csv.writer(f)
    writer.writerow(['id','source_archive','source_xml_member','xml_path','image_path','page_imageFilename','line_count','image_status'])
    writer.writerows(rows)
print(f'Found {len(archives)} ZIP archives; extracted {len(rows)} first PAGE XML pages.')
print(f'Images paired: {sum(r[-1] in ("archive_image","local_image") for r in rows)}')
print(f'Manifest: {manifest}')
print('Note: first page is based on natural XML filename ordering, not verified Django document order.')
PY