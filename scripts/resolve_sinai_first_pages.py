#!/usr/bin/env python3
"""Build a deduplicated review dataset from the first-page export manifest.
No source file changes. Image ambiguity only resolved from matching document archive
or identical content checksums across local filename candidates.
"""
import argparse,csv,hashlib,json,re,shutil,zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import xml.etree.ElementTree as ET
IMAGE_EXT={'.jpg','.jpeg','.png','.tiff','.tif','.jp2','.webp'}
EXP=re.compile(r'^export_doc(\d+)_', re.I)
STAMP=re.compile(r'_(\d{14})\.zip$',re.I)
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()
def archive_time(p):
 m=STAMP.search(p.name)
 return m.group(1) if m else datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y%m%d%H%M%S')
def image_key(row):return Path(row['page_imageFilename'].replace('\\','/')).name.casefold()
def document_id(row):
 m=EXP.match(Path(row['source_archive']).name)
 return m.group(1) if m else None
def embedded_images(path,image_name):
 result=[]
 try:
  with zipfile.ZipFile(path) as z:
   for member in z.infolist():
    if not member.is_dir() and Path(member.filename).name.casefold()==image_name and Path(member.filename).suffix.lower() in IMAGE_EXT:
     result.append((member.filename,z.read(member)))
 except (OSError,zipfile.BadZipFile) :pass
 return result
def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('manifest',type=Path)
 ap.add_argument('media',type=Path)
 ap.add_argument('out',type=Path)
 args=ap.parse_args()
 with args.manifest.open(newline='',encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
 groups=defaultdict(list)
 for row in rows:
  did=document_id(row)
  if did:groups[(did,Path(row['source_xml_member']).name.casefold())].append(row)
  else:groups[('unknown:'+row['id'],Path(row['source_xml_member']).name.casefold())].append(row)
 # Index content-addressable possible filenames, but NEVER select an arbitrary divergent file.
 needed={image_key(r) for r in rows if r['page_imageFilename']}
 candidates=defaultdict(list)
 for p in args.media.rglob('*'):
  if p.is_file() and p.suffix.lower() in IMAGE_EXT and p.name.casefold() in needed:
   candidates[p.name.casefold()].append(p)
 args.out.mkdir(parents=True,exist_ok=True)
 (args.out/'pagexml').mkdir(exist_ok=True)
 (args.out/'images').mkdir(exist_ok=True)
 history=[]; selected=[]
 for (doc,page),items in sorted(groups.items()):
  items.sort(key=lambda r:(archive_time(Path(r['source_archive'])),r['source_archive']))
  best=items[-1]
  key=image_key(best); arc=Path(best['source_archive'])
  image_data=None; origin=''; status='unresolved'
  # Priority 1: image embedded alongside XML in selected export.
  embedded=embedded_images(arc,key) if key else []
  if len(embedded)==1:
   origin=f'embedded:{arc}:{embedded[0][0]}';image_data=embedded[0][1];status='embedded_selected_export'
  elif len(embedded)>1:
   hashes={hashlib.sha256(blob).hexdigest() for _,blob in embedded}
   if len(hashes)==1:
    origin='identical_embedded_copies';image_data=embedded[0][1];status='embedded_identical'
  # Priority 2: image embedded in alternate export of SAME document/page, if all copies agree.
  if image_data is None and key:
   alts=[]
   for item in items[:-1]:
    alts.extend(embedded_images(Path(item['source_archive']),key))
   if alts and len({hashlib.sha256(blob).hexdigest() for _,blob in alts})==1:
    origin='same_doc_page_embedded_export';image_data=alts[0][1];status='same_doc_export_image'
  # Priority 3: local candidate identical across every collision.
  if image_data is None and key and candidates[key]:
   byhash=defaultdict(list)
   for p in candidates[key]:byhash[sha(p)].append(p)
   if len(byhash)==1:
    src=candidates[key][0];origin=str(src);image_data=src.read_bytes();status='identical_local_images'
   else:
    status='ambiguous_distinct_local_images'
  xml=Path(best['xml_path'])
  ident=f'doc{doc}_{Path(page).stem}'
  output_xml=args.out/'pagexml'/f'{ident}.xml'
  if xml.exists():shutil.copy2(xml,output_xml)
  else:status='missing_xml'
  if image_data is not None:
   ext=Path(best['page_imageFilename']).suffix.lower() or '.jpg'
   output_image=args.out/'images'/f'{ident}{ext}'
   output_image.write_bytes(image_data)
   image_file=str(output_image)
  else:image_file=''
  selected.append({'document_id':doc,'page':page,'manuscript_archive':arc.name,'source_xml':str(xml),
                   'selected_xml':str(output_xml) if output_xml.exists() else '',
                   'selected_image':image_file,'image_status':status,'image_evidence':origin,
                   'image_candidates':len(candidates.get(key,[])), 'exports':len(items),
                   'timestamp':archive_time(arc)})
  history.extend([{'document_id':doc,'page':page,'selected':item is best,'source_archive':item['source_archive'],
                   'source_xml':item['xml_path'],'export_time':archive_time(Path(item['source_archive'])),
                   'xml_sha256':sha(Path(item['xml_path'])) if Path(item['xml_path']).exists() else ''} for item in items])
 for filename,data in [('selected_manifest.csv',selected),('export_history.csv',history)]:
  with (args.out/filename).open('w',encoding='utf-8',newline='') as f:
   if data:
    writer=csv.DictWriter(f,fieldnames=data[0].keys());writer.writeheader();writer.writerows(data)
 print('Distinct document/page records:',len(selected))
 print('Retained export history entries:',len(history))
 for status in sorted({r['image_status'] for r in selected}):
  print(f"{status}: {sum(r['image_status']==status for r in selected)}")
 print('Output:',args.out/'selected_manifest.csv')
 print('WARNING: page selection within each ZIP was inherited from the first extractor; Django page order not verified.')
if __name__=='__main__':main()