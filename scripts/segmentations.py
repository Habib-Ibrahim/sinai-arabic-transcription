"""Build or verify the Sinai PAGE geometry packages. Python 3.10+, standard library."""
import argparse
import csv
from collections import Counter
import hashlib
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1] / 'segmentations'
NS = 'http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15'
ET.register_namespace('', NS)
ET.register_namespace('xsi', 'http://www.w3.org/2001/XMLSchema-instance')
Q = '{' + NS + '}'
FIELDS = 'package image width height regions lines polygons baselines missing_region_coords outside_vertices source_xml_sha256 xml_sha256'.split()
SUMMARY = 'package source pages segmented lines polygons baselines missing_region_coords outside_vertices zip_sha256'.split()
ALLOWED = {'PcGts', 'Metadata', 'Creator', 'Created', 'LastChange', 'Page',
           'TextRegion', 'Coords', 'TextLine', 'Baseline'}
ATTRS = {'{http://www.w3.org/2001/XMLSchema-instance}schemaLocation', 'imageFilename',
         'imageWidth', 'imageHeight', 'id', 'points', 'custom'}

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def readcsv(name):
    with (ROOT / name).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))

def writecsv(name, fields, rows):
    with (ROOT / name).open('w', encoding='utf-8', newline='') as f:
        out = csv.DictWriter(f, fieldnames=fields, lineterminator='\n')
        out.writeheader()
        out.writerows(rows)

def sources(path):
    if path.is_dir():
        for p in sorted(path.rglob('*.xml')):
            if p.name.lower() != 'mets.xml':
                yield p.name, p.read_bytes()
    else:
        with ZipFile(path) as z:
            for n in sorted(z.namelist()):
                if n.endswith('.xml') and Path(n).name.lower() != 'mets.xml':
                    yield Path(n).name, z.read(n)

def geometry(raw):
    root = ET.fromstring(raw)
    before = [(e.tag, e.attrib.copy()) for e in root.iter() if e.tag in (Q+'Coords', Q+'Baseline')]
    for node in root.iter():
        for child in list(node):
            if child.tag == Q+'TextEquiv':
                node.remove(child)
    ET.indent(root, space='  ')
    xml = ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'
    after = [(e.tag, e.attrib) for e in ET.fromstring(xml).iter() if e.tag in (Q+'Coords', Q+'Baseline')]
    check(before == after, 'Coordinate change')
    return xml

def inspect(xml, name):
    root = ET.fromstring(xml)
    check(root.tag == Q+'PcGts', name)
    for e in root.iter():
        check(e.tag.startswith(Q) and e.tag[len(Q):] in ALLOWED, e.tag)
        check(set(e.attrib) <= ATTRS, str(set(e.attrib)-ATTRS))
        if e.tag not in (Q+'Creator', Q+'Created', Q+'LastChange'):
            check(not (e.text or '').strip(), name)
        check(not (e.tail or '').strip(), name)
        if 'custom' in e.attrib:
            check(re.fullmatch(r'structure \{type:[\w-]+;\}', e.get('custom')), name)
    page, = root.findall(Q+'Page')
    image = page.attrib['imageFilename']
    check(Path(image).stem + '.xml' == name and not re.search(r'[/\\:]', image), image)
    width, height = (int(page.attrib[k]) for k in ('imageWidth', 'imageHeight'))
    check(min(width, height)>0, name)
    lines = page.findall('.//'+Q+'TextLine')
    regions = page.findall('.//'+Q+'TextRegion')
    outside = 0
    for kind, minimum in [('Coords', 3), ('Baseline', 2)]:
        for el in page.iter(Q+kind):
            pts = el.attrib['points'].split()
            check(len(pts) >= minimum, (name, kind, pts))
            for pt in pts:
                x, y = map(int, pt.split(','))
                outside += not (0 <= x < width and 0 <= y < height)
    return dict(image=image, width=width, height=height, regions=len(regions), lines=len(lines),
                polygons=sum(x.find(Q+'Coords') is not None for x in lines),
                baselines=sum(x.find(Q+'Baseline') is not None for x in lines),
                missing_region_coords=sum(x.find(Q+'Coords') is None for x in regions),
                outside_vertices=outside, xml_sha256=digest(xml))

def build(folder):
    pages, totals = [], []
    for row in readcsv('sources.csv'):
        pkg, src = row['package'], row['source']
        check(re.fullmatch(r'[a-z0-9-]+', pkg) and Path(src).name == src, pkg)
        path = ROOT / (pkg+'.zip')
        seen = set()
        counts = Counter()
        with ZipFile(path, 'w') as z:
            for name, raw in sources(folder/src):
                check(name.casefold() not in seen, name)
                seen.add(name.casefold())
                xml = geometry(raw)
                stats = inspect(xml, name)
                pages.append(dict(package=pkg, source_xml_sha256=digest(raw), **stats))
                counts['pages'] += 1
                for field in SUMMARY[4:-1]:
                    counts[field] += stats[field]
                if stats['lines']:
                    counts['segmented'] += 1
                    z.writestr(ZipInfo(name), xml, compress_type=ZIP_DEFLATED, compresslevel=9)
                else:
                    check(stats['regions']==0, name+' has region-only geometry')
                    pages[-1]['xml_sha256'] = ''
        check(counts['segmented'], pkg)
        totals.append(dict(package=pkg, source=src, **counts, zip_sha256=digest(path.read_bytes())))
        print(pkg, counts, path.stat().st_size, flush=True)
    writecsv('pages.csv', FIELDS, pages)
    writecsv('inventory.csv', SUMMARY, totals)

def verify():
    pages, inventory = readcsv('pages.csv'), readcsv('inventory.csv')
    check(readcsv('sources.csv') == [dict(package=r['package'], source=r['source']) for r in inventory], 'sources')
    packages = {r['package'] for r in inventory}
    check(len(packages)==len(inventory) and packages=={p['package'] for p in pages}, 'packages')
    check({x.stem for x in ROOT.glob('*.zip')} == packages, 'archive list')
    for row in inventory:
        pkg = row['package']
        path = ROOT / (pkg+'.zip')
        check(digest(path.read_bytes())==row['zip_sha256'], pkg)
        records = [p for p in pages if p['package']==pkg]
        expected = {Path(p['image']).stem+'.xml':p for p in records if int(p['lines'])}
        check(len(records)==int(row['pages']) and len(expected)==int(row['segmented']), pkg)
        check(len({p['image'].casefold() for p in records})==len(records), pkg)
        for k in SUMMARY[4:-1]:
            check(sum(int(p[k]) for p in records)==int(row[k]), (pkg,k))
        with ZipFile(path) as z:
            check(sorted(z.namelist()) == sorted(expected), pkg)
            for name, p in expected.items():
                for k, v in inspect(z.read(name), name).items():
                    check(str(v)==p[k], (pkg, name, k))
    print('Verified', len(packages), 'packages and', len(pages), 'source records')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, help='Rebuild in place from the specified export directory')
    args = parser.parse_args()
    if args.build:
        build(args.build)
    verify()
