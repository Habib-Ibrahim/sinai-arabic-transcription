#!/usr/bin/env python3
"""Read selected eScriptorium Document.line_offset values via running Django.

Requires the live local runserver's environment and the PAGE pilot manifest.
Read-only; does not print server secrets. Records the raw stored setting and
maps it against Document constants. Unknown conventions fail closed.
"""
import argparse,csv,json,os,subprocess,sys
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument('pilot_csv',type=Path);p.add_argument('output_csv',type=Path)
    p.add_argument('--app',type=Path,default=Path.home()/'escriptorium-local/runtime/escriptorium-src/app')
    p.add_argument('--venv-python',type=Path,default=Path.home()/'escriptorium-local/runtime/escriptorium-venv/bin/python')
    a=p.parse_args()
    with a.pilot_csv.open(newline='',encoding='utf8') as f:
        ids=sorted({int(r['document_id']) for r in csv.DictReader(f)})
    ps=subprocess.run(['pgrep','-f','[m]anage.py runserver 127.0.0.1:8000'],capture_output=True,text=True)
    if ps.returncode or not ps.stdout.strip():p.error('Running local eScriptorium server not found')
    pid=ps.stdout.splitlines()[0].strip()
    env=os.environ.copy()
    for item in (Path('/proc')/pid/'environ').read_bytes().split(b'\0'):
        if b'=' in item:
            k,v=item.split(b'=',1)
            env[os.fsdecode(k)]=os.fsdecode(v)
    code="""
import csv,sys
from django.apps import apps
D=apps.get_model('core','Document')
rows=[]
for ident in %r:
    try:
        d=D.objects.get(pk=ident)
        raw=d.line_offset
        choices=[('baseline',getattr(D,'LINE_OFFSET_BASELINE',object())),
                 ('topline',getattr(D,'LINE_OFFSET_TOPLINE',object())),
                 ('centerline',getattr(D,'LINE_OFFSET_CENTERLINE',object()))]
        names=[k for k,v in choices if raw==v]
        offset=names[0] if len(names)==1 else 'UNKNOWN'
        rows.append((ident,str(raw),offset,str(d.name)))
    except D.DoesNotExist:
        rows.append((ident,'MISSING','UNKNOWN',''))
w=csv.writer(sys.stdout)
w.writerow(['document_id','raw_line_offset','line_offset','document_name'])
w.writerows(rows)
""" % ids
    proc=subprocess.run([str(a.venv_python),'manage.py','shell','-c',code],
                        cwd=a.app,env=env,capture_output=True,text=True)
    if proc.returncode:p.error('Django read failed: '+proc.stderr[-1500:])
    # Django shell may print banners. Keep only well-formed CSV records.
    reader=csv.DictReader(proc.stdout.splitlines())
    records=list(reader)
    if not records or len(records)!=len(ids) or any(r.get('line_offset') not in ('baseline','topline','centerline') for r in records):
        p.error('Unknown/missing line-offset settings. Diagnostic output: '+proc.stdout[-1500:])
    a.output_csv.parent.mkdir(parents=True,exist_ok=True)
    if a.output_csv.exists():p.error('Output exists; refuse overwrite')
    a.output_csv.write_text(proc.stdout,encoding='utf8')
    print(json.dumps({'documents':len(records),'counts':{v:sum(r['line_offset']==v for r in records) for v in ['baseline','topline','centerline']},'csv':str(a.output_csv)},indent=2))
if __name__=='__main__':main()
