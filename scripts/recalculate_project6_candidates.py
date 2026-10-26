#!/usr/bin/env python3
"""Resumable, read-only Kraken mask candidate generation from Project 6 PAGE XML ZIPs.

No eScriptorium DB access or mutation. Original XML never overwritten.
Writes candidate PAGE XML under per-document folders, with only mask Coords changed,
and a JSONL manifest of successes/failures. --limit-pages 1000 for pilot.
Requires matching full-resolution image files: --images-root directory indexed
by source page filename. Ambiguous or missing images are SKIPPED (fail closed).
"""
import argparse,csv,hashlib,json,os,re,sys,tempfile,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image
import numpy as np
from kraken.lib.segmentation import calculate_polygonal_environment

def local(tag):return tag.rsplit('}',1)[-1]
def coords(s):
    try:return [[int(float(x)),int(float(y))] for x,y in (t.split(',') for t in s.split())]
    except (ValueError,TypeError,AttributeError):return []
def lines_and_regions(root):
    out=[]
    def walk(elem,region=None):
        if local(elem.tag)=='TextRegion':
            node=next((x for x in elem if local(x.tag)=='Coords'),None)
            region=coords(node.get('points')) if node is not None else None
        if local(elem.tag)=='TextLine':
            b=next((x for x in elem if local(x.tag)=='Baseline'),None)
            c=next((x for x in elem if local(x.tag)=='Coords'),None)
            if b is not None and coords(b.get('points')):
                out.append((elem,b,c,coords(b.get('points')),region))
        for ch in elem:walk(ch,region)
    walk(root)
    return out
def hashbytes(blob):return hashlib.sha256(blob).hexdigest()
def digestfile(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def find_image(member,images_root,archive,shape):
    # Authoritative relation: document_N.zip -> media/documents/N/<folio>.
    # Never substitute a similarly named folio in another manuscript.
    doc_id=archive.stem.removeprefix('document_')
    if not doc_id.isdigit():return None,0
    folder=images_root/'documents'/doc_id
    if not folder.is_dir():return None,0
    stem=Path(member).stem.casefold()
    matches=[]
    for path in folder.iterdir():
        if (path.is_file() and path.stem.casefold()==stem and
            path.suffix.lower() in ('.jpg','.jpeg','.png','.tif','.tiff','.webp')):
            try:
                with Image.open(path) as im:
                    if im.size==shape:matches.append(path)
            except (OSError,ValueError):pass
    return (matches[0] if len(matches)==1 else None),len(matches)
def compute(root,im,offset='baseline'):
    arr=lines_and_regions(root)
    if not arr:return 0,0
    baseline=[x[3] for x in arr]
    topline={'baseline':False,'topline':True,'centerline':None}[offset]
    done=0;failed=0
    for i,(_,_,c,b,region) in enumerate(arr):
        context=[other for j,other in enumerate(baseline) if j!=i]
        if region and len(region)>=3:context.append(region+[region[0]])
        try:
            masks=calculate_polygonal_environment(im,[b],suppl_obj=context,
                                                    scale=(1200,0),topline=topline)
            if not masks or not masks[0] or len(masks[0])<3 or c is None:
                failed+=1;continue
            mask=masks[0]
            if len(mask)>50:
                # approximate_polygon import is version-specific; do not
                # fabricate exact equivalence or simplify until verified.
                pass
            pts=' '.join(f'{int(x)},{int(y)}' for x,y in mask)
            c.set('points',pts);done+=1
        except Exception:failed+=1
    return done,failed

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup_dir',type=Path)
    p.add_argument('images_root',type=Path)
    p.add_argument('output_dir',type=Path)
    p.add_argument('--limit-pages',type=int,default=1000)
    p.add_argument('--line-offset',choices=['baseline','topline','centerline'],required=True)
    p.add_argument('--max-documents',type=int,default=None)
    p.add_argument('--document-ids',nargs='*',type=int,help='Restrict to document IDs in frozen Project 6 backup')
    p.add_argument('--pilot-manifest',type=Path,help='Strict CSV whitelist (source_archive, member, document_id)')
    p.add_argument('--offsets-csv',type=Path,help='Verified per-document offsets from Django')
    p.add_argument('--dry-run',action='store_true',help='Audit source/image matching without generating masks')
    a=p.parse_args()
    for source in [a.backup_dir,a.images_root]:
        if not source.is_dir():p.error(f'Not a directory: {source}')
    if a.limit_pages<1:p.error('--limit-pages must be positive')
    if a.output_dir.resolve()==a.backup_dir.resolve() or a.output_dir.resolve()==a.images_root.resolve():
        p.error('Output directory must not be the source')
    a.output_dir.mkdir(parents=True,exist_ok=True)
    chosen=None
    offsets={}
    if a.pilot_manifest:
        if not a.offsets_csv:p.error('--pilot-manifest requires --offsets-csv')
        with a.pilot_manifest.open(newline='',encoding='utf8') as pf:
            chosen={(r['source_archive'],r['member']):int(r['document_id']) for r in csv.DictReader(pf)}
        with a.offsets_csv.open(newline='',encoding='utf8') as of:
            offsets={int(r['document_id']):r['line_offset'] for r in csv.DictReader(of)}
        if not chosen:p.error('Pilot manifest empty')
        if any(x not in ('baseline','topline','centerline') for x in offsets.values()):p.error('Unknown line offsets')
        if not set(chosen.values()).issubset(offsets):p.error('Missing document line-offset entries')
    archives=sorted(a.backup_dir.glob('document_*.zip'))
    if a.document_ids:
        wanted={f'document_{n}.zip' for n in a.document_ids}
        archives=[z for z in archives if z.name in wanted]
        if len(archives)!=len(wanted):p.error('Some --document-ids are absent from backup')
    if a.max_documents is not None:archives=archives[:a.max_documents]
    manifest=a.output_dir/'pages.jsonl'
    completed=set()
    if manifest.is_file():
        for line in manifest.read_text().splitlines():
            try:
                r=json.loads(line)
                if r.get('status')=='candidate_saved' and Path(r['output']).exists():
                    completed.add((r['source_archive'],r['member']))
            except (json.JSONDecodeError,KeyError):pass
    handled=0;success=0;skipped=0
    with manifest.open('a',encoding='utf8') as log:
        for archive in archives:
            if handled>=a.limit_pages:break
            with zipfile.ZipFile(archive) as z:
                for member in z.namelist():
                    if handled>=a.limit_pages:break
                    if not member.lower().endswith('.xml') or Path(member).name.lower()=='mets.xml':continue
                    key=(archive.name,member)
                    if chosen is not None and key not in chosen:continue
                    if key in completed:continue
                    handled+=1
                    doc_id=int(archive.stem.split('_')[-1])
                    if chosen is not None and chosen[key]!=doc_id:raise ValueError('Pilot document-ID mismatch')
                    actual_offset=offsets[doc_id] if chosen is not None else a.line_offset
                    record=dict(source_archive=archive.name,member=member,document_id=doc_id,source_sha256=digestfile(archive))
                    try:
                        xml=z.read(member)
                        root=ET.fromstring(xml)
                        page=next(x for x in root.iter() if local(x.tag)=='Page')
                        dims=int(page.get('imageWidth')),int(page.get('imageHeight'))
                        image,n=find_image(member,a.images_root,archive,dims)
                        if image is None:raise ValueError(f'Image resolution/name match count={n}')
                        if a.dry_run:
                            record.update(status='image_match_verified',image=str(image),input_xml_sha256=hashbytes(xml))
                            success+=1
                            log.write(json.dumps(record,ensure_ascii=False)+'\n');log.flush()
                            continue
                        with Image.open(image) as opened:im=opened.convert('L')
                        calc,failed=compute(root,im,actual_offset)
                        if calc==0:raise ValueError('No successful mask recalculations')
                        target=a.output_dir/'candidates'/archive.stem
                        safe_member=Path(member)
                        if safe_member.is_absolute() or '..' in safe_member.parts:
                            raise ValueError('Unsafe PAGE XML archive member path')
                        destination=target/safe_member
                        destination.parent.mkdir(parents=True,exist_ok=True)
                        if destination.exists():raise FileExistsError(f'Candidate output already exists {destination}')
                        payload=ET.tostring(root,encoding='utf-8',xml_declaration=True)
                        with tempfile.NamedTemporaryFile(dir=target,suffix='.tmp',delete=False) as tmp:
                            tmp.write(payload);tmp_path=Path(tmp.name)
                        os.replace(tmp_path,destination)
                        record.update(status='candidate_saved',output=str(destination),
                           input_xml_sha256=hashbytes(xml),candidate_xml_sha256=hashbytes(payload),
                           image=str(image),image_sha256=digestfile(image),
                           lines_recalculated=calc,lines_failed=failed,line_offset=actual_offset)
                        success+=1
                    except Exception as exc:
                        record.update(status='skipped',reason=str(exc));skipped+=1
                    log.write(json.dumps(record,ensure_ascii=False)+'\n');log.flush()
            print(f'{archive.name}: visited {handled} new pages; candidates {success}, skipped {skipped}',flush=True)
    if chosen is not None and not completed and handled!=len(chosen) and a.limit_pages>=len(chosen):
        print('WARNING: Did not visit every pilot manifest page',file=sys.stderr)
    print(json.dumps(dict(new_pages=handled,candidates=success,skipped=skipped,
                          manifest=str(manifest),image_lookup='document_id_scoped'),indent=2))
if __name__=='__main__':main()
