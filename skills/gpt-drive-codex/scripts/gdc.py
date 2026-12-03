#!/usr/bin/env python3
"""GPT Drive Codex: scoped filesystem handoffs, no cloud transport or daemon."""
import argparse
import contextlib
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone

VERSION = '0.3.0'
SCHEMA = 1
MARKER = '.gpt-drive-codex-project.json'
PRIVATE = '.gpt-drive-codex'
PRODUCT = 'docs/collaboration/PRODUCT_TO_ENGINEERING_HANDOFF.md'
ENGINEERING = 'docs/collaboration/ENGINEERING_TO_PRODUCT_HANDOFF.md'
LEGACY_PRODUCT = 'docs/collaboration/CHATGPT_TO_CODEX_HANDOFF.md'
LEGACY_ENGINEERING = 'docs/collaboration/CODEX_TO_CHATGPT_HANDOFF.md'
BLOCK = (b'\n\n<!-- GPT-DRIVE-CODEX:BEGIN -->\n'
         b'For cross-agent Handoff, receiving handoffs, or shared project sync, use\n'
         b'$gpt-drive-codex. Read .gpt-drive-codex/config.json for this project only.\n'
         b'Use Google Drive Desktop local folders; Drive connector is emergency-only.\n'
         b'Project governance and user authorization remain authoritative.\n'
         b'<!-- GPT-DRIVE-CODEX:END -->\n')
DENY_PARTS = {'.git', 'node_modules', '.codex', '.claude', '.agents', PRIVATE,
              'private', 'profiles', 'profile', 'sessions', 'session', '__pycache__',
              '.tmp', '.cache', 'credentials', 'cookies', 'raw', 'reasoning'}
SECRET = re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|'
                    rb'AKIA[0-9A-Z]{16}|(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{20,}|'
                    rb'(?i:api[_-]?key|access[_-]?token|password|client[_-]?secret)'
                    rb'\s*[=:]\s*[\"\x27]?[A-Za-z0-9/+_-]{16,}')

class Stop(Exception):
    pass

def require(ok, reason):
    if not ok:
        raise Stop(reason)

def now():
    return datetime.now(timezone.utc).isoformat()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def safe(root, rel):
    require(isinstance(rel, str) and rel and '\\' not in rel and '\x00' not in rel,
            'INVALID_PATH')
    q = PurePosixPath(rel)
    require(not q.is_absolute() and all(x not in ('', '.', '..') for x in rel.split('/')),
            'INVALID_PATH')
    p = root
    for part in q.parts:
        p = p / part
        require(not p.is_symlink(), 'SYMLINK_BLOCKED')
    if p.exists():
        require(p.is_file() and p.stat().st_nlink == 1, 'NOT_REGULAR_SINGLE_LINK_FILE')
    return p

def read(root, rel):
    p = safe(root, rel)
    return p.read_bytes() if p.exists() else None

def sha(root, rel):
    b = read(root, rel)
    return digest(b) if b is not None else None

def atomic(root, rel, data):
    p = safe(root, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    # Recheck parent after mkdir; never follow a link.
    p = safe(root, rel)
    temp = p.with_name(p.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('xb') as f:
            os.chmod(temp, 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, p)
    finally:
        if temp.exists():
            temp.unlink()

def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode()

def load(root, rel):
    b = read(root, rel)
    require(b is not None, 'MISSING_CONFIGURATION_OR_RECORD')
    return json.loads(b)

def write_json(root, rel, obj):
    atomic(root, rel, encoded(obj))

def root_path(p):
    p = Path(p).expanduser().absolute()
    require(p.is_dir() and p.resolve() == p, 'ROOT_MISSING_OR_SYMLINKED')
    return p

def roots_distinct(a, b):
    require(a != b and a not in b.parents and b not in a.parents, 'OVERLAPPING_ROOTS')

def check_path(rel, cfg):
    q = PurePosixPath(rel)
    require(not any(x.lower() in DENY_PARTS for x in q.parts), 'EXCLUDED_PATH')
    require(not any(x.lower().startswith('.env') and x != '.env.example' for x in q.parts),
            'EXCLUDED_ENV')
    require(not any(x.lower().endswith(('.pem', '.key', '.p12', '.pfx')) or
                    x.lower().startswith(('.tmp_', 'id_rsa', 'id_ed25519')) for x in q.parts),
            'EXCLUDED_PRIVATE_OR_TEMP')
    require(rel not in (MARKER, 'AGENTS.md', 'AGENTS.override.md', 'CLAUDE.md'),
            'CONTROL_OR_AGENT_RULE_PATH_NOT_PAYLOAD')
    require(not any(fnmatch.fnmatchcase(rel, x) for x in cfg.get('exclude', [])),
            'PROJECT_EXCLUDED_PATH')

def scan(data):
    require(not SECRET.search(data), 'SECRET_PATTERN_DETECTED_CONTENT_REDACTED')

def configured(project):
    project = root_path(project)
    c = load(project, PRIVATE + '/config.json')
    require(c.get('schema') == SCHEMA, 'UNSUPPORTED_CONFIG_SCHEMA')
    require(c.get('canonical') == str(project), 'CANONICAL_BINDING_CHANGED_REINITIALIZE')
    mirror = root_path(c['mirror'])
    roots_distinct(project, mirror)
    for root in (project, mirror):
        require(load(root, MARKER).get('project_id') == c['project_id'], 'WRONG_PROJECT_MARKER')
    require(c['handoffs']['inbound'] != c['handoffs']['outbound'], 'DUPLICATE_HANDOFF_PATH')
    return project, mirror, c

@contextlib.contextmanager
def lock(project):
    p = project / PRIVATE / 'lock'
    require(not p.is_symlink(), 'SYMLINK_BLOCKED')
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise Stop('BUSY_OR_STALE_LOCK_CHECK_RUNNING_PROCESS_BEFORE_REMOVAL')
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        p.unlink()

def state(project):
    rel = PRIVATE + '/state.json'
    return load(project, rel) if safe(project, rel).exists() else {'schema': SCHEMA, 'baselines': {}}

def git_head(project):
    r = subprocess.run(['git', '-C', str(project), 'rev-parse', 'HEAD'], capture_output=True)
    return r.stdout.decode().strip() if r.returncode == 0 else None

def git_exclusion(project):
    """Inspect effective Git rules without changing index/config or reading private files."""
    prefix = ['git', '-C', str(project)]
    repo = subprocess.run(prefix + ['rev-parse', '--show-toplevel'], capture_output=True)
    if repo.returncode != 0:
        rules = read(project, '.gitignore') or b''
        active = [line.strip() for line in rules.splitlines()
                  if line.strip() and not line.lstrip().startswith(b'#')]
        covered = bool(active) and active[-1] in (b'/.gpt-drive-codex/', b'.gpt-drive-codex/')
        return {'status': 'ROOT_RULE_PRESENT_NO_GIT' if covered else 'MISSING',
                'git_repository': False, 'effective_git_check': False}
    tracked = subprocess.run(prefix + ['ls-files', '-z', '--', PRIVATE], capture_output=True)
    if tracked.returncode != 0:
        return {'status': 'CHECK_FAILED', 'git_repository': True}
    count = len([x for x in tracked.stdout.split(b'\0') if x])
    if count:
        return {'status': 'TRACKED_PRIVATE_FILES', 'tracked_count': count, 'git_repository': True}
    probes = [PRIVATE + '/', PRIVATE + '/config.json', PRIVATE + '/backups/probe.md']
    results = [subprocess.run(prefix + ['check-ignore', '-q', '--no-index', '--', probe],
                              capture_output=True).returncode for probe in probes]
    return {'status': 'IGNORED' if all(x == 0 for x in results) else
            'MISSING' if all(x in (0, 1) for x in results) else 'CHECK_FAILED',
            'git_repository': True, 'effective_git_check': True}

def protect_private(project, allow_append):
    result = git_exclusion(project)
    require(result['status'] not in ('TRACKED_PRIVATE_FILES', 'CHECK_FAILED'),
            'PRIVATE_GIT_EXCLUSION_' + result['status'])
    if result['status'] in ('IGNORED', 'ROOT_RULE_PRESENT_NO_GIT'):
        return result, None
    require(allow_append, 'PRIVATE_GIT_EXCLUSION_REQUIRED_USE_PROTECT_PRIVATE_OR_PROJECT_POLICY')
    old = read(project, '.gitignore')
    new = (old or b'') + (b'\n' if old and not old.endswith(b'\n') else b'') + b'/.gpt-drive-codex/\n'
    transfer(project, '.gitignore', new, digest(old) if old is not None else None)
    result = git_exclusion(project)
    require(result['status'] in ('IGNORED', 'ROOT_RULE_PRESENT_NO_GIT'),
            'PRIVATE_GIT_EXCLUSION_STILL_INEFFECTIVE')
    return result, old

def initial_handoff_paths(project, mirror, requested):
    # Probe only the known filenames. Existing handoffs keep their location.
    defaults = {'inbound': PRODUCT, 'outbound': ENGINEERING}
    legacy = {'inbound': LEGACY_PRODUCT, 'outbound': LEGACY_ENGINEERING}
    selected = {}
    for direction, path in requested.items():
        if path is not None:
            selected[direction] = path
            continue
        candidates = [candidate for candidate in (defaults[direction], legacy[direction])
                      if any(safe(root, candidate).is_file() for root in (project, mirror))]
        require(len(candidates) <= 1, 'AMBIGUOUS_HANDOFF_PATH_SPECIFY_' + direction.upper())
        if candidates:
            selected[direction] = candidates[0]
    # If one old inbox already exists, use the other old name for a missing peer.
    fallback = legacy if any(path in legacy.values() for path in selected.values()) else defaults
    return {direction: selected.get(direction, path) for direction, path in fallback.items()}


def init(a):
    project, mirror = root_path(a.project), root_path(a.mirror)
    roots_distinct(project, mirror)
    config_rel = PRIVATE + '/config.json'
    requested = {'inbound': a.product_handoff, 'outbound': a.engineering_handoff}
    if safe(project, config_rel).exists():
        p, m, c = configured(project)
        require(m == mirror and all(path is None or path == c['handoffs'][direction]
                                    for direction, path in requested.items()),
                'INIT_CONFIG_DIFF_USE_DOCUMENTED_REBIND')
        protect_private(project, getattr(a, 'protect_private', False))
        return doctor(argparse.Namespace(project=str(project)))
    handoffs = initial_handoff_paths(project, mirror, requested)
    c = {'schema': SCHEMA, 'skill_version': VERSION, 'project_id': uuid.uuid4().hex,
         'canonical': str(project), 'mirror': str(mirror), 'exclude': [],
         'handoffs': handoffs}
    # Validate all destinations before writing any project files.
    safe(project, config_rel)
    for rel in c['handoffs'].values():
        check_path(rel, c)
        for root in (project, mirror):
            safe(root, rel)
    require(handoffs['inbound'] != handoffs['outbound'], 'DUPLICATE_HANDOFF_PATH')
    for root in (project, mirror):
        require(read(root, MARKER) is None, 'EXISTING_PROJECT_MARKER_ADOPT_EXPLICITLY')
    require(read(project, 'AGENTS.override.md') is None, 'AGENTS_OVERRIDE_REQUIRES_MANUAL_ENTRY')
    old = read(project, 'AGENTS.md')
    require(old is None or b'GPT-DRIVE-CODEX:' not in old, 'EXISTING_OR_MALFORMED_RULE_BLOCK')
    protection, ignore_before = protect_private(project, getattr(a, 'protect_private', False))
    # Preserve existing handoffs. WAITING templates are not work authorization.
    marker = {'schema': SCHEMA, 'project_id': c['project_id'], 'handoffs': c['handoffs']}
    for root in (project, mirror):
        write_json(root, MARKER, marker)
        for direction, rel in c['handoffs'].items():
            if read(root, rel) is None:
                atomic(root, rel, f'# Current {direction} Handoff\n\nStatus: WAITING\nNo task published.\n'.encode())
    write_json(project, config_rel, c)
    if ignore_before is not None:
        atomic(project, PRIVATE + '/backups/gitignore.before', ignore_before)
    write_json(project, PRIVATE + '/entry.json', {'original_missing': old is None,
                                                'block_sha256': digest(BLOCK)})
    if old is not None:
        atomic(project, PRIVATE + '/backups/AGENTS.before', old)
    atomic(project, 'AGENTS.md', (old or b'') + BLOCK)
    s = state(project)
    for rel in c['handoffs'].values():
        h = sha(project, rel)
        if h == sha(mirror, rel):
            s['baselines'][rel] = h
    write_json(project, PRIVATE + '/state.json', s)
    return {'status': 'INITIALIZED', 'project_id': c['project_id'], 'cloud': 'NOT_VERIFIED',
            'baseline': 'HANDOFFS_ONLY_USE_BASELINE_OR_FIRST_EXPLICIT_TRANSFER',
            'private_git_exclusion': protection}

def doctor(a):
    project, mirror, c = configured(a.project)
    b = read(project, 'AGENTS.md') or b''
    protection = git_exclusion(project)
    ready = BLOCK in b and read(project, 'AGENTS.override.md') is None
    status = 'CONFIG_OK' if ready else 'ENTRY_ATTENTION'
    if protection['status'] not in ('IGNORED', 'ROOT_RULE_PRESENT_NO_GIT'):
        status = 'PRIVATE_GIT_EXCLUSION_ATTENTION'
    return {'status': status, 'private_git_exclusion': protection, 'version': VERSION,
            'schema': c['schema'], 'project_id': c['project_id'], 'canonical': str(project),
            'mirror': str(mirror), 'entry_present': BLOCK in b,
            'git_head': git_head(project), 'cloud': 'NOT_VERIFIED',
            'desktop': 'DIRECTORY_ACCESSIBLE_NOT_CLIENT_SYNC_HEALTH',
            'handoffs': c['handoffs']}

def path_list(file):
    value = json.loads(Path(file).read_text())
    require(isinstance(value, list) and value and all(isinstance(x, str) for x in value),
            'EXPLICIT_NONEMPTY_PATH_ARRAY_REQUIRED')
    require(len(value) == len(set(value)), 'DUPLICATE_PATH')
    return value

def baseline(a):
    project, mirror, c = configured(a.project)
    with lock(project):
        s = state(project)
        hs = {}
        for rel in path_list(a.paths):
            check_path(rel, c)
            data = read(project, rel)
            require(data is not None, 'BASELINE_FILE_MISSING')
            scan(data)
            h = digest(data)
            require(h == sha(mirror, rel), 'BASELINE_REQUIRES_IDENTICAL_FILES')
            hs[rel] = h
        s['baselines'].update(hs)
        write_json(project, PRIVATE + '/state.json', s)
    return {'status': 'BASELINE_VERIFIED', 'files': len(hs), 'cloud': 'NOT_VERIFIED'}

def handoff(a):
    project, mirror, c = configured(a.project)
    source = project if a.direction == 'outbound' else mirror
    paths = path_list(a.paths)
    summary = Path(a.summary).read_bytes()
    scan(summary)
    for rel in paths:
        check_path(rel, c)
        data = read(source, rel)
        require(data is not None, 'SOURCE_MISSING')
        scan(data)
    rel = c['handoffs'][a.direction]
    require(c['handoffs']['inbound' if a.direction == 'outbound' else 'outbound'] not in paths,
            'OPPOSITE_HANDOFF_FORBIDDEN')
    meta = {'schema': SCHEMA, 'project_id': c['project_id'], 'id': uuid.uuid4().hex,
            'direction': a.direction, 'status': 'READY', 'updated_at': now(),
            'source_git_head': git_head(project) if source == project else None,
            'changed_files': list(dict.fromkeys(paths + [rel]))}
    body = ('# Current Handoff\n\n<!-- gdc-meta: ' + json.dumps(meta, ensure_ascii=False) +
            ' -->\n\nStatus: READY\nFrom: ' + ('Engineering' if source == project else 'Product') +
            '\nTo: ' + ('Product' if source == project else 'Engineering') +
            '\n\n## Changed Files / Sync Scope\n' +
            '\n'.join('- `' + x + '`' for x in meta['changed_files']) +
            '\n\n## Result, evidence, remaining work and next owner\n\n').encode() + summary
    with lock(project):
        old = read(source, rel)
        if old is not None:
            atomic(project, PRIVATE + '/backups/handoff-' + meta['id'] + '.md', old)
        jr = PRIVATE + '/handoffs/' + meta['id'] + '.json'
        journal = {'handoff_id': meta['id'], 'path': rel, 'direction': a.direction,
                   'before_sha256': digest(old) if old is not None else None,
                   'sha256': digest(body), 'status': 'PREPARED', 'cloud': 'NOT_VERIFIED',
                   'backup': PRIVATE + '/backups/handoff-' + meta['id'] + '.md' if old is not None else None}
        write_json(project, jr, journal)
        try:
            transfer(source, rel, body, journal['before_sha256'])
            journal['status'] = 'LOCAL_READBACK_PASS'
            write_json(project, jr, journal)
        except (Stop, OSError):
            journal['status'] = 'PARTIAL_STOPPED'
            write_json(project, jr, journal)
            raise
    return {'status': 'DRAFT_READY_SOURCE_ONLY', 'id': meta['id'], 'path': rel,
            'next': 'plan then apply; not delivered', 'cloud': 'NOT_VERIFIED'}

def metadata(data, c, direction, paths):
    text = data.decode('utf-8')
    # Only header declarations count; examples/body evidence cannot override readiness.
    header = re.split(r'(?m)^#{2,6}\s', text, maxsplit=1)[0]
    header = re.sub(r'(?ms)^\s*(```|~~~).*?^\s*\1[^\n]*$', '', header)
    statuses = re.findall(r'(?m)^\s*(?:Status|状态)\s*[:：]\s*([^\n]+)',
                          header.replace('**', ''))
    primary = lambda value: value.strip().split('/', 1)[0].strip()
    states = [primary(x) for x in statuses]
    matches = re.findall(r'<!-- gdc-meta: (.+?) -->', text)
    require(len(matches) <= 1, 'MULTIPLE_HANDOFF_METADATA')
    if matches:
        meta = json.loads(matches[0])
        require(meta.get('project_id') == c['project_id'] and meta.get('direction') == direction,
                'HANDOFF_PROJECT_OR_DIRECTION_MISMATCH')
        require(states, 'HANDOFF_VISIBLE_STATUS_MISSING')
        require(all(x == primary(meta.get('status', '')) for x in states),
                'HANDOFF_STATUS_CONTRADICTION')
        require(primary(meta.get('status', '')) == 'READY', 'HANDOFF_NOT_READY')
        require(set(meta['changed_files']) == set(paths), 'HANDOFF_SCOPE_MISMATCH')
        cloud = meta.get('cloud_return')
        if 'cloud_return' in meta:
            require(direction == 'inbound' and isinstance(cloud, dict), 'INVALID_CLOUD_RETURN')
            hashes = cloud.get('file_sha256')
            handoff_path = c['handoffs'][direction]
            require(isinstance(hashes, dict) and set(hashes) == set(paths) - {handoff_path}
                    and all(h is None or isinstance(h, str) and re.fullmatch('[0-9a-f]{64}', h)
                            for h in hashes.values()), 'INVALID_CLOUD_RETURN_FILE_HASHES')
            base_id = cloud.get('base_plan_id')
            require(isinstance(base_id, str) and re.fullmatch('[0-9a-f]{32}', base_id),
                    'INVALID_CLOUD_RETURN_BASE_PLAN_ID')
        return meta['id'], cloud
    require(len(set(states)) <= 1, 'HANDOFF_STATUS_CONTRADICTION')
    require(states and states[0] == 'READY', 'LEGACY_HANDOFF_NOT_READY_USE_EXPLICIT_ADAPTER')
    # Support explicit bullet/table paths in the designated legacy scope section only.
    section = re.search(r'(?m)^#{1,3} [^\n]*(?:Changed Files|Sync Scope)[^\n]*\n', text)
    require(section is not None, 'LEGACY_SCOPE_MISSING')
    tail = text[section.end():]
    end = re.search(r'(?m)^#{1,3} ', tail)
    scope = tail[:end.start()] if end else tail
    listed = set()
    for line in scope.splitlines():
        if re.match(r'\s*(?:[-*] |\|)', line):
            for candidate in re.findall(r'`([^`]+)`', line):
                if '/' in candidate or re.search(r'\.[a-zA-Z0-9]+$', candidate):
                    listed.add(candidate)
    require(listed == set(paths), 'LEGACY_SCOPE_MISMATCH_USE_EXPLICIT_ADAPTER')
    return 'legacy-' + digest(data)[:16], None

def cloud_base(project, mirror, c, s, cloud):
    plan_id = cloud['base_plan_id']
    base = load(project, PRIVATE + '/plans/' + plan_id + '.json')
    receipt = load(project, PRIVATE + '/receipts/' + plan_id + '.json')
    manifest = base['manifest_path']
    require(base['project_id'] == c['project_id'] and base['direction'] == 'outbound'
            and base['config_sha256'] == sha(project, PRIVATE + '/config.json')
            and receipt['status'] == 'LOCAL_READBACK_PASS'
            and receipt['manifest_sha256'] == base['manifest_sha256']
            and s['baselines'].get(manifest) == base['manifest_sha256'] == sha(mirror, manifest),
            'CLOUD_BASE_NOT_CURRENT')
    return {e['path']: e['sha256'] for e in base['entries']}

def check_cloud_worktree(project, rel):
    # Byte baselines catch worktree edits. Git also catches staged edits and mode changes.
    prefix = ['git', '-C', str(project), '--no-optional-locks', '--literal-pathspecs']
    result = subprocess.run(prefix + ['status', '--porcelain=v1', '--untracked-files=no',
                                      '--no-renames', '--', rel], capture_output=True)
    require(result.returncode == 0, 'CLOUD_RETURN_REQUIRES_GIT_WORKTREE')
    require(not result.stdout, 'CLOUD_RETURN_DIRTY_TARGET:' + rel)

def make_plan(a):
    project, mirror, c = configured(a.project)
    src, dst = (project, mirror) if a.direction == 'outbound' else (mirror, project)
    paths = path_list(a.paths)
    own = c['handoffs'][a.direction]
    opposite = c['handoffs']['inbound' if a.direction == 'outbound' else 'outbound']
    require(opposite not in paths, 'OPPOSITE_HANDOFF_FORBIDDEN')
    require(own in paths, 'OWN_HANDOFF_MUST_BE_IN_SCOPE')
    with lock(project):
        s = state(project)
        handoff_data = read(src, own)
        require(handoff_data is not None, 'SOURCE_MISSING')
        hid, cloud = metadata(handoff_data, c, a.direction, paths)
        outbound = cloud_base(project, mirror, c, s, cloud) if cloud is not None else {}
        entries = []
        for rel in paths:
            check_path(rel, c)
            b = handoff_data if rel == own else read(src, rel)
            h = digest(b) if b is not None else None
            if b is not None:
                scan(b)
            is_cloud_payload = cloud is not None and rel != own
            if is_cloud_payload:
                require(h == cloud['file_sha256'][rel], 'CLOUD_RETURN_SOURCE_NOT_READY:' + rel)
                require(h is not None or rel in outbound, 'CLOUD_RETURN_DELETE_WITHOUT_BASE:' + rel)
            else:
                require(b is not None, 'SOURCE_MISSING')
            d = sha(dst, rel)
            known = rel in s['baselines']
            base = s['baselines'].get(rel)
            # Missing destination is safe only for a genuinely new path.
            ok = d == h or (known and d == base) or (not known and d is None)
            require(ok, 'SYNC_CONFLICT_BASELINE_OR_DESTINATION_CHANGED:' + rel)
            if is_cloud_payload:
                require(d == h or d == outbound.get(rel), 'CLOUD_RETURN_BASE_CONFLICT:' + rel)
                if d != h:
                    check_cloud_worktree(project, rel)
            entries.append({'path': rel, 'sha256': h, 'bytes': len(b) if b is not None else 0,
                            'before_sha256': d})
        pid = uuid.uuid4().hex
        public_rel = 'docs/collaboration/GPT_DRIVE_CODEX_' + a.direction.upper() + '_SYNC.json'
        require(public_rel not in paths, 'MANIFEST_IS_CONTROL_NOT_PAYLOAD')
        manifest = {'schema': SCHEMA, 'project_id': c['project_id'], 'plan_id': pid,
                    'handoff_id': hid, 'direction': a.direction, 'generated_at': now(),
                    'source_git_head': git_head(project) if a.direction == 'outbound' else None, 'entries': entries}
        mb = encoded(manifest)
        d = sha(dst, public_rel)
        require(d is None and public_rel not in s['baselines'] or
                d == s['baselines'].get(public_rel) and public_rel in s['baselines'],
                'SYNC_MANIFEST_CONFLICT')
        plan = dict(manifest, manifest_path=public_rel, manifest_data=manifest,
                    manifest_before=d, manifest_sha256=digest(mb),
                    config_sha256=sha(project, PRIVATE + '/config.json'))
        write_json(project, PRIVATE + '/plans/' + pid + '.json', plan)
    return {'status': 'PLANNED', 'plan_id': pid, 'files': len(entries), 'cloud': 'NOT_VERIFIED'}

def transfer(root, rel, data, expected):
    """Preserve existing local inode; cloud file ID continuity requires separate evidence."""
    p = safe(root, rel)
    if data is None:
        require(expected is not None and sha(root, rel) == expected,
                'DESTINATION_CHANGED_DURING_SYNC:' + rel)
        p.unlink()
        require(sha(root, rel) is None, 'LOCAL_READBACK_MISMATCH:' + rel)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    require(sha(root, rel) == expected, 'DESTINATION_CHANGED_DURING_SYNC:' + rel)
    p = safe(root, rel)
    if expected is None:
        f = p.open('xb')
    else:
        f = p.open('r+b')
    with f:
        # Recheck through open descriptor, catching an ordinary competing writer.
        require(expected is None or digest(f.read()) == expected,
                'DESTINATION_CHANGED_DURING_SYNC:' + rel)
        f.seek(0)
        f.write(data)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    require(sha(root, rel) == digest(data), 'LOCAL_READBACK_MISMATCH:' + rel)

def apply(a):
    project, mirror, c = configured(a.project)
    require(re.fullmatch('[0-9a-f]{32}', a.plan_id), 'INVALID_PLAN_ID')
    with lock(project):
        plan = load(project, PRIVATE + '/plans/' + a.plan_id + '.json')
        require(plan['project_id'] == c['project_id'] and plan['config_sha256'] ==
                sha(project, PRIVATE + '/config.json'), 'PLAN_PROJECT_OR_CONFIG_CHANGED')
        src, dst = (project, mirror) if plan['direction'] == 'outbound' else (mirror, project)
        own = c['handoffs'][plan['direction']]
        entries = sorted(plan['entries'], key=lambda e: e['path'] == own)
        # Transfer manifest before final Handoff publication.
        entries.insert(len(entries) - 1, {'path': plan['manifest_path'],
                         'sha256': plan['manifest_sha256'],
                         'before_sha256': plan['manifest_before'], 'control': True})
        jr = PRIVATE + '/receipts/' + a.plan_id + '.json'
        j = load(project, jr) if safe(project, jr).exists() else {
            'schema': SCHEMA, 'project_id': c['project_id'], 'plan_id': a.plan_id,
            'manifest_sha256': plan['manifest_sha256'], 'handoff_id': plan['handoff_id'],
            'direction': plan['direction'], 'status': 'APPLYING', 'files': [],
            'cloud': 'NOT_VERIFIED', 'started_at': now()}
        done = {e['path']: e['sha256'] for e in j['files']}
        handoff_data = read(src, own)
        require(handoff_data is not None, 'SOURCE_MISSING')
        hid, cloud = metadata(handoff_data, c, plan['direction'],
                              [e['path'] for e in plan['entries']])
        require(hid == plan['handoff_id'], 'PLAN_HANDOFF_ID_MISMATCH')
        if cloud is not None:
            cloud_base(project, mirror, c, state(project), cloud)
        # Check whole scope before first write; changed files only, no recursive reads.
        data = {}
        for e in entries:
            rel = e['path']
            check_path(rel, c)
            if e.get('control'):
                b = encoded(plan['manifest_data'])
            else:
                b = handoff_data if rel == own else read(src, rel)
            require((digest(b) if b is not None else None) == e['sha256'],
                    'SOURCE_CHANGED_REPLAN:' + rel)
            if b is not None:
                scan(b)
            d = sha(dst, rel)
            allowed = (e['before_sha256'], e['sha256']) if rel in done else (e['before_sha256'],)
            # A crash after unlink but before the receipt update is recoverable from the backup.
            if b is None and d is None and e['before_sha256'] is not None:
                backup = PRIVATE + '/backups/' + a.plan_id + '/' + rel
                if sha(project, backup) == e['before_sha256']:
                    allowed += (None,)
            require(d in allowed, 'DESTINATION_CHANGED_REPLAN:' + rel)
            is_cloud_payload = cloud is not None and rel in cloud['file_sha256']
            if is_cloud_payload and rel not in done and d != e['sha256']:
                check_cloud_worktree(project, rel)
            data[rel] = b
        write_json(project, jr, j)
        try:
            for e in entries:
                rel, h = e['path'], e['sha256']
                if rel in done:
                    require(sha(dst, rel) == h, 'RESUME_DESTINATION_DIVERGED:' + rel)
                    continue
                require(sha(project, PRIVATE + '/config.json') == plan['config_sha256'],
                        'CONFIG_CHANGED_DURING_SYNC')
                for root in (project, mirror):
                    require(load(root, MARKER).get('project_id') == c['project_id'],
                            'PROJECT_MARKER_CHANGED_DURING_SYNC')
                if not e.get('control'):
                    require(sha(src, rel) == h, 'SOURCE_CHANGED_DURING_SYNC:' + rel)
                old = read(dst, rel)
                current = digest(old) if old is not None else None
                if current != h:
                    require(current == e['before_sha256'], 'DESTINATION_CHANGED_DURING_SYNC:' + rel)
                if cloud is not None and rel in cloud['file_sha256'] and current != h:
                    check_cloud_worktree(project, rel)
                if old is not None:
                    atomic(project, PRIVATE + '/backups/' + a.plan_id + '/' + rel, old)
                if current != h:
                    transfer(dst, rel, data[rel], e['before_sha256'])
                j['files'].append({'path': rel, 'sha256': h, 'readback': 'MATCH'})
                write_json(project, jr, j)
            # Final scope readback catches ordinary asynchronous drift.
            for e in entries:
                require(sha(dst, e['path']) == e['sha256'], 'FINAL_READBACK_DIVERGED')
            s = state(project)
            s['baselines'].update({e['path']: e['sha256'] for e in entries})
            write_json(project, PRIVATE + '/state.json', s)
            j['status'] = 'LOCAL_READBACK_PASS'
            j['finished_at'] = now()
            write_json(project, jr, j)
        except (Stop, OSError):
            j['status'] = 'PARTIAL_STOPPED'
            write_json(project, jr, j)
            raise
    return {'status': j['status'], 'plan_id': a.plan_id, 'files': len(j['files']),
            'cloud': 'NOT_VERIFIED', 'receipt': jr,
            'delivery': 'DESKTOP_PENDING_OR_UNKNOWN_NO_SERVER_CLAIM'}

def inspect(a):
    project, mirror, c = configured(a.project)
    require(re.fullmatch('[0-9a-f]{32}', a.plan_id), 'INVALID_PLAN_ID')
    j = load(project, PRIVATE + '/receipts/' + a.plan_id + '.json')
    plan = load(project, PRIVATE + '/plans/' + a.plan_id + '.json')
    dst = mirror if plan['direction'] == 'outbound' else project
    require(j['project_id'] == c['project_id'], 'RECEIPT_PROJECT_MISMATCH')
    matches = all(sha(dst, e['path']) == e['sha256'] for e in j['files'])
    return dict(j, current_local_readback='MATCH' if matches else 'DRIFT', cloud='NOT_VERIFIED')

def detach(a):
    project, mirror, c = configured(a.project)
    with lock(project):
        old = read(project, 'AGENTS.md')
        require(old is not None and old.count(BLOCK) == 1, 'EDITED_ENTRY_BLOCK_MANUAL_REVIEW')
        b = old.replace(BLOCK, b'', 1)
        atomic(project, 'AGENTS.md', b)
        # Preserve project files, handoffs, history and configuration for reactivation.
    return {'status': 'ENTRY_REMOVED', 'data': 'PRESERVED', 'cloud': 'NOT_VERIFIED'}

def entry(a):
    project, mirror, c = configured(a.project)
    with lock(project):
        old = read(project, 'AGENTS.md') or b''
        require(read(project, 'AGENTS.override.md') is None, 'AGENTS_OVERRIDE_REQUIRES_MANUAL_ENTRY')
        if BLOCK not in old:
            require(b'GPT-DRIVE-CODEX:' not in old, 'EDITED_ENTRY_BLOCK_MANUAL_REVIEW')
            atomic(project, 'AGENTS.md', old + BLOCK)
    return {'status': 'ENTRY_PRESENT'}

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version', action='version', version=VERSION)
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ['init', 'doctor', 'baseline', 'handoff', 'plan', 'apply', 'inspect', 'detach', 'entry']:
        q = sub.add_parser(name)
        q.add_argument('--project', required=True, help='Explicit canonical project root; never inferred')
        if name == 'init':
            q.add_argument('--mirror', required=True)
            q.add_argument('--protect-private', action='store_true',
                           help='If needed, append a scoped root ignore rule; preserve existing rules')
            q.add_argument('--product-handoff', help='Project-relative product-to-engineering handoff path')
            q.add_argument('--engineering-handoff', help='Project-relative engineering-to-product handoff path')
        if name in ('baseline', 'handoff', 'plan'):
            q.add_argument('--paths', required=True, help='JSON array of explicit relative file paths')
        if name in ('handoff', 'plan'):
            q.add_argument('--direction', choices=['inbound', 'outbound'], required=True)
        if name == 'handoff':
            q.add_argument('--summary', required=True, help='Local Markdown result/evidence/next steps')
        if name in ('apply', 'inspect'):
            q.add_argument('--plan-id', required=True)
    a = p.parse_args(argv)
    funcs = {'init': init, 'doctor': doctor, 'baseline': baseline, 'handoff': handoff,
             'plan': make_plan, 'apply': apply, 'inspect': inspect, 'detach': detach, 'entry': entry}
    try:
        print(json.dumps(funcs[a.cmd](a), ensure_ascii=False, indent=2))
        return 0
    except (Stop, OSError, ValueError, KeyError, TypeError) as e:
        # OSError filenames or malformed JSON contents can be private; only Stop has safe reasons.
        reason = str(e) if isinstance(e, Stop) else type(e).__name__
        print(json.dumps({'status': 'STOPPED', 'reason': reason}, ensure_ascii=False))
        return 2

if __name__ == '__main__':
    sys.exit(main())
