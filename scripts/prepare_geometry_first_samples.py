#!/usr/bin/env python3
"""Prepare matched raw PAGE XML plus validation images for the historical
geometry-first Sinai pipeline. Never modify any input archives or eScriptorium.
Images and XML must have identical dimensions; fail closed otherwise.

The historical scripts' page keys are folio names (e.g. 24r) and can collide
across manuscripts. This tool deliberately uses a per-manuscript output folder.
"""
import argparse,csv,io,json,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
import cv2,numpy as np

EXT={'.png','.jpg','.jpeg','.tif','.tiff','.webp'}
def page_size(xml):
    root=ET.fromstring(xml)
    p=next((x for x in root.iter() if x.tag.rsplit('}',1)[-1]=='Page'),None)
    if p is None:raise ValueError('PAGE element missing')
    return int(p.get('imageWidth')),int(p.get('imageHeight'))

def image_from(outer,inner,member,expected):
    stem=Path(member).stem.casefold()
    for z in (inner,outer):
        candidates=[n for n in z.namelist() if Path(n).stem.casefold()==stem and Path(n).suffix.lower() in EXT]
        for name in candidates:
            raw=np.frombuffer(z.read(name),np.uint8)
            im=cv2.imdecode(raw,cv2.IMREAD_COLOR)
            if im is not None and tuple(im.shape[1::-1])==expected:
                return im,name
    return None,None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('validation_zip',type=Path)
    p.add_argument('project6_backup',type=Path)
    p.add_argument('identity_csv',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--manuscripts',nargs='+',default=['sinai_212','sinai_217','sinai_218'])
    p.add_argument('--max-pages-per-manuscript',type=int,default=4)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    if a.max_pages_per_manuscript<1:p.error('max-pages-per-manuscript must be positive')
    with a.identity_csv.open(newline='',encoding='utf8') as f:
        matches=[r for r in csv.DictReader(f) if r.get('status')=='matched' and r.get('manuscript') in a.manuscripts]
    counts={};done=[];issues=[];raw_open={};val_open={}
    with zipfile.ZipFile(a.validation_zip) as outer:
        try:
            for row in matches:
                ms=row['manuscript']
                if counts.get(ms,0)>=a.max_pages_per_manuscript:continue
                try:
                    rname=row['archive'];vname=row['validation_export']
                    if rname not in raw_open:raw_open[rname]=zipfile.ZipFile(a.project6_backup/rname)
                    if vname not in val_open:val_open[vname]=zipfile.ZipFile(io.BytesIO(outer.read(vname)))
                    xml=raw_open[rname].read(row['xml_member'])
                    expected=page_size(xml)
                    im,image_member=image_from(outer,val_open[vname],row['validation_folio'],expected)
                    if im is None:raise ValueError('No exact-resolution validation image')
                    folio=Path(row['validation_folio']).stem
                    folder=a.output/ms
                    folder.mkdir(parents=True,exist_ok=True)
                    xml_path=folder/(folio+'.xml');image_path=folder/(folio+'.jpg')
                    if xml_path.exists() or image_path.exists():
                        raise ValueError('Output exists; refuse overwrite (choose new output directory)')
                    # Write staged temporary files, then rename; never touch source.
                    tmp_xml=xml_path.with_suffix('.xml.tmp')
                    tmp_image=image_path.with_suffix('.jpg.tmp')
                    tmp_xml.write_bytes(xml)
                    if not cv2.imwrite(str(tmp_image)+'.jpg',im,[cv2.IMWRITE_JPEG_QUALITY,96]):
                        raise OSError('Unable to write image')
                    tmp_xml.rename(xml_path)
                    Path(str(tmp_image)+'.jpg').rename(image_path)
                    counts[ms]=counts.get(ms,0)+1
                    done.append(dict(manuscript=ms,folio=folio,raw_zip=rname,raw_member=row['xml_member'],
                       validation_image_member=image_member,width=expected[0],height=expected[1],
                       sample_dir=str(folder),xml=str(xml_path),image=str(image_path)))
                except (KeyError,ValueError,OSError,ET.ParseError,zipfile.BadZipFile) as e:
                    issues.append(dict(manuscript=ms,folio=row.get('validation_folio'),error=str(e)))
        finally:
            for z in [*raw_open.values(),*val_open.values()]:z.close()
    (a.output/'input_manifest.json').write_text(json.dumps({'pages':done,'issues':issues},indent=2))
    print(json.dumps({'pages_prepared':len(done),'by_manuscript':counts,'issues':issues},indent=2))
if __name__=='__main__':main()
