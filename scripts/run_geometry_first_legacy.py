#!/usr/bin/env python3
"""Run the original September geometry-first stage per manuscript.

Requires unmodified uploaded sinai_geometry_first_pass.py copied to
legacy/geometry_first/. Runs read-only against staged XML/images.
Later v3/v5 reports and classification_v2.csv are NOT in the six uploaded
scripts and must be located before v4/vertical/fragment stages can run.
"""
import argparse,json,subprocess,sys
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('staged_samples',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--legacy-script',type=Path,
        default=Path('legacy/geometry_first/sinai_geometry_first_pass.py'))
    a=p.parse_args()
    if not a.legacy_script.is_file():p.error(
      'Legacy first-pass script missing. Copy the uploaded sinai_geometry_first_pass(1).py to '+str(a.legacy_script))
    if not a.staged_samples.is_dir():p.error('Staged sample folder not found')
    a.output.mkdir(parents=True,exist_ok=True)
    outcomes=[]
    for folder in sorted(a.staged_samples.glob('sinai_*')):
        if not folder.is_dir() or not list(folder.glob('*.xml')):continue
        dest=a.output/folder.name
        if dest.exists():p.error('Refusing to overwrite existing output '+str(dest))
        dest.mkdir()
        cmd=[sys.executable,str(a.legacy_script.resolve()),str(folder.resolve()),str(dest.resolve())]
        r=subprocess.run(cmd,capture_output=True,text=True)
        outcomes.append(dict(manuscript=folder.name,status='ok' if r.returncode==0 else 'failed',
            returncode=r.returncode,stdout=r.stdout[-4000:],stderr=r.stderr[-4000:]))
        print(folder.name, 'OK' if r.returncode==0 else 'FAILED',flush=True)
    (a.output/'run_report.json').write_text(json.dumps(outcomes,indent=2))
    if any(x['returncode'] for x in outcomes):raise SystemExit(1)
if __name__=='__main__':main()
