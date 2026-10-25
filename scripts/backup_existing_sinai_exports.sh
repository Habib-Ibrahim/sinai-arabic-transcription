#!/usr/bin/env bash
# Non-destructive inventory + backup of all *existing exported* PAGE XML records.
# IMPORTANT: historical ZIP exports are NOT guaranteed to reflect current Django data.
set -euo pipefail
MEDIA="${1:-$HOME/escriptorium-local/data/media}"
DEST="${2:-$HOME/sinai-htr-backups/$(date +%Y%m%d_%H%M%S)}"
test -d "$MEDIA" || { echo "Media directory not found: $MEDIA" >&2; exit 2; }
test ! -e "$DEST" || { echo "Destination exists; refusing overwrite: $DEST" >&2; exit 2; }
mkdir -p "$DEST"
python3 - "$MEDIA" "$DEST" <<'PY'
import csv,hashlib,os,re,shutil,sys,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
media=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2]).resolve()
archives=out/'source_archives'
xmls=out/'exported_pagexml'
archives.mkdir();xmls.mkdir()
records=[]
fails=[]
zips=sorted(media.rglob('*.zip'))
sinaizips=[z for z in zips if 'sinai' in z.name.lower()]
def safe(s):return re.sub('[^a-zA-Z0-9_.-]','_',s)
def sha(b):return hashlib.sha256(b).hexdigest()
def pagexml(raw):
    try:
        root=ET.fromstring(raw)
        return any(e.tag.rsplit('}',1)[-1]=='Page' for e in root.iter())
    except ET.ParseError:return False
for arc in sinaizips:
    rel=arc.relative_to(media)
    copied=archives/rel
    copied.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(arc,copied)
    try:
        with zipfile.ZipFile(arc) as z:
            for i,m in enumerate(z.infolist()):
                if m.is_dir() or not m.filename.lower().endswith('.xml'):continue
                if m.file_size>40*1024*1024:
                    fails.append([str(rel),m.filename,'XML too large (>40MB)']);continue
                raw=z.read(m)
                if not pagexml(raw):continue
                # content address prevents overwrite and preserves distinct revisions
                filehash=sha(raw)
                xp=xmls/filehash[:2]/(filehash+'.xml')
                xp.parent.mkdir(exist_ok=True)
                if not xp.exists():xp.write_bytes(raw)
                records.append([str(rel),m.filename,str(xp.relative_to(out)),filehash,len(raw)])
    except (zipfile.BadZipFile,RuntimeError,OSError,ValueError) as e:
        fails.append([str(rel),'',str(e)])
with (out/'manifest.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['source_zip','xml_member','backup_xml','sha256','size_bytes']);w.writerows(records)
with (out/'errors.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['source_zip','member','error']);w.writerows(fails)
with (out/'archive_checksums.sha256').open('w',encoding='utf-8') as f:
    for src in sorted(archives.rglob('*.zip')):
        h=hashlib.sha256()
        with src.open('rb') as stream:
            for block in iter(lambda:stream.read(2**20),b''):h.update(block)
        f.write(f'{h.hexdigest()}  {src.relative_to(out)}\n')
print('BACKUP:',out)
print('Sinai ZIP exports copied:',len(sinaizips))
print('PAGE XML records recovered:',len(records))
print('Distinct XML revisions:',len(set(r[3] for r in records)))
print('Errors:',len(fails))
print('CAUTION: This backs up available historical ZIP exports. It is not a current-state export of all eScriptorium documents.')
PY
