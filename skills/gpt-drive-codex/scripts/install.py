#!/usr/bin/env python3
"""Install/update/remove the skill folder only. Never change global Agent rules."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid

RECEIPT = '.gdc-install.json'

def generated(p):
    return '__pycache__' in p.parts or p.suffix == '.pyc'

def inventory(root):
    result = {}
    for p in sorted(root.rglob('*')):
        if p.is_symlink():
            raise ValueError('SYMLINK_BLOCKED')
        if p.is_file() and p.name != RECEIPT and not generated(p):
            result[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result

def copy_ignore(directory, names):
    return {name for name in names
            if name == '__pycache__' or name.endswith('.pyc')}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['install', 'uninstall'])
    ap.add_argument('--skills-dir', required=True, help='e.g. ~/.agents/skills or isolated test directory')
    a = ap.parse_args()
    source = Path(__file__).resolve().parents[1]
    parent = Path(a.skills_dir).expanduser().absolute()
    if parent.resolve() != parent:
        raise ValueError('SYMLINKED_INSTALL_ROOT')
    dest = parent / 'gpt-drive-codex'
    if dest.is_symlink():
        raise ValueError('SYMLINKED_INSTALL_DESTINATION')
    if dest.exists():
        receipt = dest / RECEIPT
        if not receipt.is_file() or receipt.is_symlink():
            raise ValueError('UNMANAGED_INSTALL_REFUSED')
        old = json.loads(receipt.read_text())
        if inventory(dest) != old['inventory']:
            raise ValueError('MODIFIED_INSTALL_PRESERVE_AND_REVIEW')
        if a.action == 'install' and inventory(source) == old['inventory']:
            print(json.dumps({'status': 'ALREADY_INSTALLED', 'path': str(dest)}))
            return
    elif a.action == 'uninstall':
        print(json.dumps({'status': 'NOT_INSTALLED'}))
        return
    require_safe = dest != source and source not in dest.parents and dest not in source.parents
    if not require_safe:
        raise ValueError('INSTALL_OVERLAPS_SOURCE')
    parent.mkdir(parents=True, exist_ok=True)
    backup = None
    stage = parent / ('.gdc-stage-' + uuid.uuid4().hex)
    if a.action == 'install':
        inv = inventory(source)
        shutil.copytree(source, stage, ignore=copy_ignore)
        if inventory(stage) != inv:
            raise ValueError('INSTALL_COPY_MISMATCH')
        (stage / RECEIPT).write_text(json.dumps({'schema': 1, 'inventory': inv}, indent=2) + '\n')
    if dest.exists():
        backup = parent / ('.gdc-backup-' + uuid.uuid4().hex)
        dest.rename(backup)
    try:
        if a.action == 'install':
            stage.rename(dest)
    except OSError:
        if backup:
            backup.rename(dest)
        raise
    print(json.dumps({'status': 'INSTALLED' if a.action == 'install' else 'UNINSTALLED_RECOVERABLY',
                      'path': str(dest), 'backup': str(backup) if backup else None}))

if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError) as e:
        print(json.dumps({'status': 'STOPPED', 'reason': str(e) if isinstance(e, ValueError)
                          and not isinstance(e, json.JSONDecodeError) else type(e).__name__}))
        sys.exit(2)
