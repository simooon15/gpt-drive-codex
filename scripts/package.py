#!/usr/bin/env python3
"""Build local distributable ZIPs from explicit public project files."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION='0.3.0'
DIST=ROOT/'dist'
DIST.mkdir(exist_ok=True)
ZIP_TIME=(2026,12,3,0,0,0)

def bundle(name, files):
    out=DIST/name
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for path,arc in sorted(files,key=lambda x:x[1]):
            assert not path.is_symlink()
            info=zipfile.ZipInfo(arc,ZIP_TIME)
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o100644 << 16
            z.writestr(info,path.read_bytes())
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        for path,arc in files:
            assert z.read(arc)==path.read_bytes()
    return {'file':name,'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),
            'bytes':out.stat().st_size,'members':len(files)}

skill=ROOT/'skills/gpt-drive-codex'
skill_files=[(p,'gpt-drive-codex/'+str(p.relative_to(skill))) for p in skill.rglob('*')
             if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc']
public_files=[ROOT/x for x in ['README.md','CHANGELOG.md','AGENTS.md','.gitignore']]
for folder in ['skills','docs','tests','scripts']:
    public_files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file()
                        and '__pycache__' not in p.parts and p.suffix!='.pyc')
records=[bundle('gpt-drive-codex-skill-'+VERSION+'.zip',skill_files),
         bundle('gpt-drive-codex-project-'+VERSION+'.zip',
                [(p,'gpt-drive-codex/'+str(p.relative_to(ROOT))) for p in public_files])]
manifest = DIST / 'SHA256.json'
previous = json.loads(manifest.read_text()) if manifest.is_file() else []
current_files = {record['file'] for record in records}
archived = [record for record in previous if record['file'] not in current_files]
manifest.write_text(json.dumps(archived + records, indent=2) + '\n')
print(json.dumps(records,indent=2))
