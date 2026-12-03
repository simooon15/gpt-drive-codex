import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'skills/gpt-drive-codex/scripts/gdc.py'
spec = importlib.util.spec_from_file_location('gdc', CLI)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.p = self.base / 'canonical'; self.p.mkdir()
        self.m = self.base / 'mirror'; self.m.mkdir()
        self.paths = self.base / 'paths.json'
        self.summary = self.base / 'summary.md'
        self.summary.write_text('Completed: source update.\nVerified: unit test.\nRemaining: Human review.\nNext owner: Product.\nStop: no release.\n')
        self.old_rules = b'# Existing rules\r\nKeep project-specific policy.\r\n'
        (self.p/'AGENTS.md').write_bytes(self.old_rules)
        self.init()
    def tearDown(self):
        self.tmp.cleanup()
    def init(self):
        return g.init(argparse.Namespace(project=str(self.p), mirror=str(self.m),
                                        product_handoff=g.PRODUCT, engineering_handoff=g.ENGINEERING, protect_private=True))
    def args(self, **kw):
        return argparse.Namespace(project=str(self.p), paths=str(self.paths), **kw)
    def setpaths(self, paths):
        self.paths.write_text(json.dumps(paths))
    def file(self, root, rel, data):
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    def prepare(self, direction='outbound', rel='docs/result.md', data=b'new'):
        src = self.p if direction == 'outbound' else self.m
        self.file(src,rel,data)
        self.setpaths([rel])
        g.handoff(self.args(direction=direction,summary=str(self.summary)))
        self.setpaths([rel,g.ENGINEERING if direction=='outbound' else g.PRODUCT])
        return g.make_plan(self.args(direction=direction))['plan_id']
    def apply(self, pid):
        return g.apply(self.args(plan_id=pid))
    def test_roundtrip_and_replay(self):
        pid=self.prepare();self.assertEqual(self.apply(pid)['status'],'LOCAL_READBACK_PASS')
        self.assertEqual((self.m/'docs/result.md').read_bytes(),b'new')
        self.assertEqual(self.apply(pid)['cloud'],'NOT_VERIFIED')
        pid=self.prepare('inbound',data=b'product change');self.apply(pid)
        self.assertEqual((self.p/'docs/result.md').read_bytes(),b'product change')
    def test_idempotent_init_preserves_rules(self):
        before=(self.p/'AGENTS.md').read_bytes(); self.init()
        self.assertEqual((self.p/'AGENTS.md').read_bytes(),before)
        self.assertTrue(before.startswith(self.old_rules))
    def test_detach_keeps_unrelated_rule_edit(self):
        with (self.p/'AGENTS.md').open('ab') as f:f.write(b'\nUser added policy.\n')
        g.detach(self.args())
        self.assertEqual((self.p/'AGENTS.md').read_bytes(), self.old_rules+b'\nUser added policy.\n')
        g.entry(self.args());self.assertEqual((self.p/'AGENTS.md').read_bytes().count(g.BLOCK),1)
    def test_edited_block_refuses_detach(self):
        p=self.p/'AGENTS.md';p.write_bytes(p.read_bytes().replace(b'For cross-agent',b'For all-agent'))
        with self.assertRaises(g.Stop):g.detach(self.args())
    def test_baseline_requires_identical(self):
        self.file(self.p,'x.md',b'A');self.file(self.m,'x.md',b'B');self.setpaths(['x.md'])
        with self.assertRaises(g.Stop):g.baseline(self.args())
        self.assertNotIn('x.md',g.state(self.p)['baselines'])
    def test_unknown_existing_destination_conflicts(self):
        self.file(self.m,'docs/result.md',b'destination new work')
        with self.assertRaises(g.Stop):self.prepare()
        self.assertEqual((self.m/'docs/result.md').read_bytes(),b'destination new work')
    def test_both_changed_conflict_no_write(self):
        self.apply(self.prepare()); self.file(self.m,'docs/result.md',b'other agent')
        with self.assertRaises(g.Stop):self.prepare(data=b'engineer')
        self.assertEqual((self.m/'docs/result.md').read_bytes(),b'other agent')
    def test_destination_changed_after_plan(self):
        pid=self.prepare();self.file(self.m,'docs/result.md',b'new cloud version')
        with self.assertRaises(g.Stop):self.apply(pid)
        self.assertNotIn(b'Status: READY',(self.m/g.ENGINEERING).read_bytes())
    def test_source_changed_after_plan(self):
        pid=self.prepare();self.file(self.p,'docs/result.md',b'changed')
        with self.assertRaises(g.Stop):self.apply(pid)
        self.assertFalse((self.m/'docs/result.md').exists())
    def test_missing_inbound_handoff_payload_preserves_canonical(self):
        rel = 'docs/result.md'
        original = b'canonical content\r\n'
        self.apply(self.prepare(rel=rel, data=original))

        self.file(self.m, rel, b'product update')
        self.setpaths([rel])
        g.handoff(self.args(direction='inbound', summary=str(self.summary)))
        (self.m / rel).unlink()

        self.setpaths([g.PRODUCT, rel])
        with self.assertRaisesRegex(g.Stop, '^SOURCE_MISSING$'):
            g.make_plan(self.args(direction='inbound'))
        self.assertEqual((self.p / rel).read_bytes(), original)

    def test_missing_previously_synced_destination_stops(self):
        self.apply(self.prepare());(self.m/'docs/result.md').unlink()
        with self.assertRaises(g.Stop):self.prepare(data=b'next')
    def test_wrong_project_marker(self):
        (self.m/g.MARKER).write_text('{"project_id":"another"}')
        with self.assertRaises(g.Stop):g.doctor(self.args())
    def test_config_rebind_invalidates_plan(self):
        pid=self.prepare();p=self.p/g.PRIVATE/'config.json';c=json.loads(p.read_text());c['exclude']=['unused/**'];p.write_text(json.dumps(c))
        with self.assertRaises(g.Stop):self.apply(pid)
    def test_no_unrelated_hydration(self):
        self.file(self.m,'unrelated/opaque.bin',b'never read')
        original=g.read;seen=[]
        def traced(root,rel):
            seen.append(rel);return original(root,rel)
        with patch.object(g,'read',traced): self.apply(self.prepare())
        self.assertNotIn('unrelated/opaque.bin',seen)
        self.assertFalse((self.p/'unrelated/opaque.bin').exists())
    def test_path_and_secret_exclusions(self):
        for rel in ['../outside','.git/config','.env','node_modules/x','evidence/private/x',
                    'profile/cookies','docs/key.pem','.tmp_foo.md','.gpt-drive-codex/state.json']:
            self.setpaths([rel])
            with self.assertRaises(g.Stop):g.handoff(self.args(direction='outbound',summary=str(self.summary)))
        with self.assertRaises(g.Stop):self.prepare(data=b'api_key = "sk-'+b'A'*40+b'"')
        self.assertFalse((self.m/'docs/result.md').exists())
    def test_env_example_allowed_but_scanned(self):
        self.apply(self.prepare(rel='.env.example',data=b'API_KEY=YOUR_KEY\n'))
        self.assertTrue((self.m/'.env.example').exists())
    def test_symlink_blocks_escape(self):
        outside=self.base/'outside';outside.mkdir();(self.p/'escape').symlink_to(outside)
        self.setpaths(['escape/file.md'])
        with self.assertRaises(g.Stop):g.handoff(self.args(direction='outbound',summary=str(self.summary)))
        self.assertEqual(list(outside.iterdir()),[])
    def test_hardlink_destination_blocked(self):
        pid=self.prepare();external=self.base/'hard';external.write_bytes(b'external')
        (self.m/'docs').mkdir(exist_ok=True)
        import os
        os.link(external,self.m/'docs/result.md')
        with self.assertRaises(g.Stop):self.apply(pid)
        self.assertEqual(external.read_bytes(),b'external')
    def test_partial_failure_then_resume_publish_last(self):
        pid=self.prepare();original=g.transfer
        def fail(root,rel,data,expected):
            if rel.endswith('_SYNC.json'):raise OSError('simulated disk failure')
            return original(root,rel,data,expected)
        with patch.object(g,'transfer',fail):
            with self.assertRaises(OSError):self.apply(pid)
        receipt=g.load(self.p,g.PRIVATE+'/receipts/'+pid+'.json')
        self.assertEqual(receipt['status'],'PARTIAL_STOPPED')
        self.assertNotIn(b'Status: READY',(self.m/g.ENGINEERING).read_bytes())
        self.assertEqual(self.apply(pid)['status'],'LOCAL_READBACK_PASS')
    def test_partial_progress_external_change_stops(self):
        pid=self.prepare();original=g.transfer
        def fail(root,rel,data,expected):
            if rel.endswith('_SYNC.json'):raise OSError('disk')
            return original(root,rel,data,expected)
        with patch.object(g,'transfer',fail):
            with self.assertRaises(OSError):self.apply(pid)
        self.file(self.m,'docs/result.md',b'external after interruption')
        with self.assertRaises(g.Stop):self.apply(pid)
    def test_existing_drive_inode_preserved(self):
        self.apply(self.prepare());inode=(self.m/'docs/result.md').stat().st_ino
        self.apply(self.prepare(data=b'another version'))
        self.assertEqual((self.m/'docs/result.md').stat().st_ino,inode)
    def test_nonready_legacy_and_opposite_scope(self):
        self.file(self.m,g.PRODUCT,b'Status: WAITING\nChanged Files\n')
        self.setpaths([g.PRODUCT])
        with self.assertRaises(g.Stop):g.make_plan(self.args(direction='inbound'))
        self.setpaths([g.PRODUCT,g.ENGINEERING])
        with self.assertRaises(g.Stop):g.make_plan(self.args(direction='inbound'))
    def test_legacy_ready_adapter(self):
        self.file(self.m,g.PRODUCT,f'**Status:** **READY / DESIGN ONLY**\n## Changed Files\n- `{g.PRODUCT}`\n'.encode())
        self.setpaths([g.PRODUCT]);pid=g.make_plan(self.args(direction='inbound'))['plan_id']
        self.apply(pid);self.assertIn(b'DESIGN ONLY',(self.p/g.PRODUCT).read_bytes())
    def test_legacy_no_scope_stop(self):
        self.file(self.m,g.PRODUCT,b'Status: READY\n')
        self.setpaths([g.PRODUCT])
        with self.assertRaises(g.Stop):g.make_plan(self.args(direction='inbound'))
    def test_inspect_detects_drift(self):
        pid=self.prepare();self.apply(pid);self.file(self.m,'docs/result.md',b'drift')
        self.assertEqual(g.inspect(self.args(plan_id=pid))['current_local_readback'],'DRIFT')
    def test_modified_manifest_conflict(self):
        self.apply(self.prepare());self.file(self.m,'docs/collaboration/GPT_DRIVE_CODEX_OUTBOUND_SYNC.json',b'changed')
        with self.assertRaises(g.Stop):self.prepare(data=b'next')
    def test_structured_scope_mismatch(self):
        pid=self.prepare()
        self.setpaths([g.ENGINEERING])
        with self.assertRaises(g.Stop):g.make_plan(self.args(direction='outbound'))
    def test_source_changes_during_apply_stops_before_handoff(self):
        pid=self.prepare();original=g.transfer
        def change(root,rel,data,expected):
            result=original(root,rel,data,expected)
            if rel=='docs/result.md':self.file(self.p,g.ENGINEERING,b'changed during run')
            return result
        with patch.object(g,'transfer',change):
            with self.assertRaises(g.Stop):self.apply(pid)
        self.assertNotIn(b'Status: READY',(self.m/g.ENGINEERING).read_bytes())
    def test_real_git_dirty_target_protected(self):
        subprocess.run(['git','init','-q',str(self.p)],check=True)
        self.file(self.p,'docs/result.md',b'base');self.file(self.m,'docs/result.md',b'base')
        subprocess.run(['git','-C',str(self.p),'add','docs/result.md'],check=True)
        subprocess.run(['git','-C',str(self.p),'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','fixture'],check=True)
        self.setpaths(['docs/result.md']);g.baseline(self.args())
        self.file(self.p,'docs/result.md',b'uncommitted canonical work')
        self.file(self.m,'docs/result.md',b'new product work')
        self.setpaths(['docs/result.md']);g.handoff(self.args(direction='inbound',summary=str(self.summary)))
        self.setpaths(['docs/result.md',g.PRODUCT])
        with self.assertRaises(g.Stop):g.make_plan(self.args(direction='inbound'))
        self.assertEqual((self.p/'docs/result.md').read_bytes(),b'uncommitted canonical work')
    def prepare_cloud_return(self):
        old_paths = ['src/main.py', 'src/old.py', 'src/obsolete.py']
        for rel in old_paths:
            self.file(self.p, rel, b'original')
        subprocess.run(['git', 'init', '-q', str(self.p)], check=True)
        git = ['git', '-C', str(self.p)]
        subprocess.run(git + ['add', '--'] + old_paths, check=True)
        subprocess.run(git + ['-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                              'commit', '-qm', 'fixture'], check=True)
        self.setpaths(old_paths)
        g.handoff(self.args(direction='outbound', summary=str(self.summary)))
        self.setpaths(old_paths + [g.ENGINEERING])
        base = g.make_plan(self.args(direction='outbound'))['plan_id']
        self.apply(base)

        self.file(self.m, 'src/main.py', b'updated')
        (self.m / 'src/old.py').rename(self.m / 'src/renamed.py')
        (self.m / 'src/obsolete.py').unlink()
        self.file(self.m, 'evidence/check.txt', b'test passed')
        paths = old_paths + ['src/renamed.py', 'evidence/check.txt', g.PRODUCT]
        config = g.load(self.p, g.PRIVATE + '/config.json')
        meta = {'schema': 1, 'id': 'test-cloud-return', 'project_id': config['project_id'],
                'direction': 'inbound', 'status': 'READY', 'changed_files': paths,
                'cloud_return': {'base_plan_id': base,
                                 'file_sha256': {rel: g.sha(self.m, rel) for rel in paths[:-1]}}}
        self.file(self.m, g.PRODUCT, f'# Handoff\n<!-- gdc-meta: {json.dumps(meta)} -->\n\nStatus: READY\n'.encode())
        self.setpaths(paths)

    def test_cloud_return_applies_and_backs_up_all_changes(self):
        self.prepare_cloud_return()
        pid = g.make_plan(self.args(direction='inbound'))['plan_id']
        self.assertEqual(self.apply(pid)['status'], 'LOCAL_READBACK_PASS')
        self.assertEqual(self.apply(pid)['status'], 'LOCAL_READBACK_PASS')
        self.assertEqual(g.read(self.p, 'src/main.py'), b'updated')
        self.assertEqual(g.read(self.p, 'src/renamed.py'), b'original')
        self.assertEqual(g.read(self.p, 'evidence/check.txt'), b'test passed')
        for rel in ['src/old.py', 'src/obsolete.py']:
            self.assertIsNone(g.read(self.p, rel))
            self.assertEqual(g.read(self.p, f'{g.PRIVATE}/backups/{pid}/{rel}'), b'original')
        self.assertEqual(g.inspect(self.args(plan_id=pid))['current_local_readback'], 'MATCH')

    def test_cloud_return_waits_for_drive_payload(self):
        self.prepare_cloud_return()
        self.file(self.m, 'src/obsolete.py', b'original')
        with self.assertRaisesRegex(g.Stop, 'CLOUD_RETURN_SOURCE_NOT_READY:src/obsolete.py'):
            g.make_plan(self.args(direction='inbound'))
        (self.m / 'src/obsolete.py').unlink()
        pid = g.make_plan(self.args(direction='inbound'))['plan_id']
        self.file(self.m, 'src/main.py', b'original')
        with self.assertRaisesRegex(g.Stop, 'SOURCE_CHANGED_REPLAN'):
            self.apply(pid)
        self.assertIsNone(g.read(self.p, 'evidence/check.txt'))

    def test_cloud_return_preserves_dirty_deletion_target_and_staged_edits(self):
        self.prepare_cloud_return()
        self.file(self.p, 'src/obsolete.py', b'unsaved in Git')
        with self.assertRaisesRegex(g.Stop, 'SYNC_CONFLICT_BASELINE_OR_DESTINATION_CHANGED:src/obsolete.py'):
            g.make_plan(self.args(direction='inbound'))
        self.assertEqual(g.read(self.p, 'src/obsolete.py'), b'unsaved in Git')
        self.file(self.p, 'src/obsolete.py', b'original')
        pid = g.make_plan(self.args(direction='inbound'))['plan_id']
        self.file(self.p, 'src/main.py', b'staged local change')
        git = ['git', '-C', str(self.p)]
        subprocess.run(git + ['add', '--', 'src/main.py'], check=True)
        self.file(self.p, 'src/main.py', b'original')
        with self.assertRaisesRegex(g.Stop, 'CLOUD_RETURN_DIRTY_TARGET:src/main.py'):
            self.apply(pid)
        self.assertEqual(subprocess.check_output(git + ['show', ':src/main.py']), b'staged local change')
        self.assertEqual(g.read(self.p, 'src/main.py'), b'original')
        self.assertEqual(g.read(self.p, 'src/old.py'), b'original')
    def test_lock_prevents_double_writer(self):
        with g.lock(self.p):
            with self.assertRaises(g.Stop):g.entry(self.args())

class InitializationTest(unittest.TestCase):
    def run_init_cli(self, project, mirror, *options):
        return subprocess.run(
            ['python3', str(CLI), 'init', '--project', str(project),
             '--mirror', str(mirror), '--protect-private', *options],
            capture_output=True, text=True,
        )

    def test_new_project_cli_defaults_use_role_names(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve() / 'project'
            mirror = project.with_name('mirror')
            project.mkdir()
            mirror.mkdir()
            result = self.run_init_cli(project, mirror)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            _, _, config = g.configured(project)
            self.assertEqual(config['handoffs'], {
                'inbound': 'docs/collaboration/PRODUCT_TO_ENGINEERING_HANDOFF.md',
                'outbound': 'docs/collaboration/ENGINEERING_TO_PRODUCT_HANDOFF.md',
            })
            for root in (project, mirror):
                self.assertTrue(all((root / path).is_file() for path in config['handoffs'].values()))
                self.assertFalse((root / g.LEGACY_PRODUCT).exists())

    def test_existing_legacy_handoff_and_binding_survive_new_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve() / 'project'
            mirror = project.with_name('mirror')
            project.mkdir()
            mirror.mkdir()
            inbox = mirror / g.LEGACY_PRODUCT
            inbox.parent.mkdir(parents=True)
            inbox.write_bytes(b'# Existing product inbox\n')
            result = self.run_init_cli(project, mirror)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            _, _, config = g.configured(project)
            self.assertEqual(config['handoffs'], {'inbound': g.LEGACY_PRODUCT, 'outbound': g.LEGACY_ENGINEERING})
            config_path = project / g.PRIVATE / 'config.json'
            # A schema-1 project records the version that first initialized it.
            config['skill_version'] = '0.1.0'
            config_path.write_bytes(g.encoded(config))
            config_before = config_path.read_bytes()
            result = self.run_init_cli(project, mirror)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout)['handoffs'], config['handoffs'])
            self.assertEqual(config_path.read_bytes(), config_before)
            self.assertEqual(inbox.read_bytes(), b'# Existing product inbox\n')
            self.assertFalse((mirror / g.PRODUCT).exists())
            self.assertFalse((mirror / g.ENGINEERING).exists())

    def test_ambiguous_existing_names_require_an_explicit_path(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve() / 'project'
            mirror = project.with_name('mirror')
            project.mkdir()
            mirror.mkdir()
            for root, path in ((project, g.PRODUCT), (mirror, g.LEGACY_PRODUCT)):
                file = root / path
                file.parent.mkdir(parents=True)
                file.write_text('Existing handoff\n')
            result = self.run_init_cli(project, mirror)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)['reason'], 'AMBIGUOUS_HANDOFF_PATH_SPECIFY_INBOUND')
            self.assertFalse((project / g.MARKER).exists())
            self.assertFalse((mirror / g.MARKER).exists())
            result = self.run_init_cli(project, mirror, '--product-handoff', g.LEGACY_PRODUCT)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((project / g.PRODUCT).read_text(), 'Existing handoff\n')

    def test_override_and_overlap_no_mutation(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t).resolve()/'p';p.mkdir();m=Path(t).resolve()/'m';m.mkdir();(p/'AGENTS.override.md').write_text('existing')
            a=argparse.Namespace(project=str(p),mirror=str(m),product_handoff=g.PRODUCT,engineering_handoff=g.ENGINEERING,protect_private=True)
            with self.assertRaises(g.Stop):g.init(a)
            self.assertFalse((p/g.MARKER).exists());self.assertFalse((m/g.MARKER).exists())
            a.mirror=str(p)
            with self.assertRaises(g.Stop):g.init(a)
    def test_preexisting_handoff_preserved(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t).resolve()/'p';p.mkdir();m=Path(t).resolve()/'m';m.mkdir()
            x=p/g.PRODUCT;x.parent.mkdir(parents=True);x.write_bytes(b'existing READY task')
            a=argparse.Namespace(project=str(p),mirror=str(m),product_handoff=g.PRODUCT,engineering_handoff=g.ENGINEERING,protect_private=True)
            g.init(a);self.assertEqual(x.read_bytes(),b'existing READY task')
    def test_custom_roles_and_future_schema_stop(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t).resolve()/'p';p.mkdir();m=Path(t).resolve()/'m';m.mkdir()
            a=argparse.Namespace(project=str(p),mirror=str(m),product_handoff='docs/collaboration/PLANNER_TO_BUILDER.md',engineering_handoff='docs/collaboration/BUILDER_TO_PLANNER.md',protect_private=True)
            g.init(a);self.assertTrue((m/a.product_handoff).exists())
            x=p/g.PRIVATE/'config.json';c=json.loads(x.read_text());c['schema']=999;x.write_text(json.dumps(c))
            with self.assertRaises(g.Stop):g.doctor(a)
    def test_missing_mount(self):
        with self.assertRaises(g.Stop):g.root_path('/no-such-drive-directory-for-gdc')

class InstallerTest(unittest.TestCase):
    def test_install_idempotent_update_protection_and_recoverable_uninstall(self):
        with tempfile.TemporaryDirectory() as t:
            script=ROOT/'skills/gpt-drive-codex/scripts/install.py'
            def run(action):
                return subprocess.run(['python3',str(script),action,'--skills-dir',str(Path(t).resolve())],capture_output=True,text=True)
            self.assertEqual(run('install').returncode,0)
            self.assertIn('ALREADY_INSTALLED',run('install').stdout)
            dest=Path(t)/'gpt-drive-codex';original=(dest/'SKILL.md').read_bytes()
            (dest/'SKILL.md').write_bytes(original+b'local customization')
            r=run('install');self.assertEqual(r.returncode,2);self.assertNotIn('local customization',r.stdout)
            self.assertEqual(run('uninstall').returncode,2)
            (dest/'SKILL.md').write_bytes(original)
            import shutil
            source=Path(t).resolve()/'new-source'
            shutil.copytree(ROOT/'skills/gpt-drive-codex',source)
            with (source/'SKILL.md').open('ab') as f:f.write(b'\nFixture upgrade.\n')
            upgrade=subprocess.run(['python3',str(source/'scripts/install.py'),'install','--skills-dir',str(Path(t).resolve())],capture_output=True,text=True)
            self.assertEqual(upgrade.returncode,0)
            self.assertIn(b'Fixture upgrade',(dest/'SKILL.md').read_bytes())
            r=run('uninstall');self.assertEqual(r.returncode,0);self.assertFalse(dest.exists())
            self.assertTrue(list(Path(t).glob('.gdc-backup-*')))


class DeepSeekHarnessCompatibilityTest(unittest.TestCase):
    def test_dsh_user_home_install_has_standard_skill_bundle(self):
        with tempfile.TemporaryDirectory() as t:
            skills_dir=Path(t).resolve()/'.dsh/skills'
            script=ROOT/'skills/gpt-drive-codex/scripts/install.py'
            result=subprocess.run(
                ['python3',str(script),'install','--skills-dir',str(skills_dir)],
                capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            dest=skills_dir/'gpt-drive-codex'
            skill=(dest/'SKILL.md').read_text()
            self.assertRegex(skill,r'(?m)^name: gpt-drive-codex$')
            self.assertRegex(skill,r'(?m)^description: .+')
            self.assertIn('DeepSeek Harness',skill)
            self.assertTrue((dest/'references/deepseek-harness.md').is_file())
            self.assertEqual(
                [p.relative_to(dest).as_posix() for p in dest.rglob('SKILL.md')],
                ['SKILL.md'])
            self.assertFalse(any('__pycache__' in p.parts for p in dest.rglob('*')))
            version=subprocess.run(
                ['python3',str(dest/'scripts/gdc.py'),'--version'],
                capture_output=True,text=True)
            self.assertEqual(version.returncode,0,version.stdout+version.stderr)
            self.assertEqual(version.stdout.strip(),'0.3.0')


class RemediationTest(unittest.TestCase):
    def setUp(self):
        self.fixture=SyncTest();self.fixture.setUp()
        self.p=self.fixture.p;self.m=self.fixture.m
    def tearDown(self):self.fixture.tearDown()
    def structured(self, visible='READY', meta='READY'):
        f=self.fixture;f.prepare()
        path=self.p/g.ENGINEERING;data=path.read_bytes()
        text=data.decode().replace('Status: READY','Status: '+visible)
        import re
        match=re.search(r'<!-- gdc-meta: (.+?) -->',text)
        value=json.loads(match.group(1));value['status']=meta
        text=text[:match.start(1)]+json.dumps(value)+text[match.end(1):]
        path.write_text(text)
        return f
    def test_metadata_ready_visible_waiting_stops(self):
        f=self.structured('WAITING')
        with self.assertRaisesRegex(g.Stop,'CONTRADICTION'):g.make_plan(f.args(direction='outbound'))
    def test_metadata_waiting_visible_ready_stops(self):
        f=self.structured('READY','WAITING')
        with self.assertRaisesRegex(g.Stop,'CONTRADICTION'):g.make_plan(f.args(direction='outbound'))
    def test_structured_ready_suffix_remains_compatible(self):
        f=self.structured('READY / DESIGN ONLY / NO IMPLEMENTATION')
        result=g.make_plan(f.args(direction='outbound'));f.apply(result['plan_id'])
    def test_structured_missing_visible_state_stops(self):
        f=self.structured();p=self.p/g.ENGINEERING;p.write_text(p.read_text().replace('Status: READY','No declaration'))
        with self.assertRaisesRegex(g.Stop,'VISIBLE_STATUS_MISSING'):g.make_plan(f.args(direction='outbound'))
    def test_legacy_duplicate_conflicting_states_stop(self):
        f=self.fixture;f.file(self.m,g.PRODUCT,('Status: READY / DESIGN ONLY\nStatus: BLOCKED\n## Changed Files\n- `'+g.PRODUCT+'`\n').encode());f.setpaths([g.PRODUCT])
        with self.assertRaisesRegex(g.Stop,'CONTRADICTION'):g.make_plan(f.args(direction='inbound'))
    def test_legacy_table_ready_suffix_compatible(self):
        f=self.fixture
        text=('**Status:** **READY / DESIGN ONLY / NO IMPLEMENTATION**\n'
              '## 0. Changed Files\n| Action | Path | Direction |\n| --- | --- | --- |\n'
              '| Modified | `'+g.PRODUCT+'` | Drive to local |\n')
        f.file(self.m,g.PRODUCT,text.encode());f.setpaths([g.PRODUCT])
        pid=g.make_plan(f.args(direction='inbound'))['plan_id'];f.apply(pid)
        self.assertIn(b'NO IMPLEMENTATION',(self.p/g.PRODUCT).read_bytes())
    def test_status_prefix_is_not_ready(self):
        f=self.structured('READY-NOT-APPROVED','READY-NOT-APPROVED')
        with self.assertRaisesRegex(g.Stop,'NOT_READY'):g.make_plan(f.args(direction='outbound'))
    def test_old_unsafe_plan_is_revalidated_on_apply(self):
        f=self.structured('BLOCKED');text=(self.p/g.ENGINEERING).read_text()
        import re
        hid=json.loads(re.search(r'<!-- gdc-meta: (.+?) -->',text).group(1))['id']
        with patch.object(g,'metadata',return_value=(hid, None)):pid=g.make_plan(f.args(direction='outbound'))['plan_id']
        with self.assertRaisesRegex(g.Stop,'CONTRADICTION'):f.apply(pid)
        self.assertFalse((self.m/'docs/result.md').exists())
    def test_handoff_both_source_inodes_and_backups_preserved(self):
        f=self.fixture
        for direction,root,rel in [('inbound',self.m,g.PRODUCT),('outbound',self.p,g.ENGINEERING)]:
            before=(root/rel).read_bytes();inode=(root/rel).stat().st_ino
            f.file(root,'docs/new.md',b'body');f.setpaths(['docs/new.md'])
            result=g.handoff(f.args(direction=direction,summary=str(f.summary)))
            self.assertEqual((root/rel).stat().st_ino,inode)
            self.assertEqual((self.p/g.PRIVATE/'backups'/('handoff-'+result['id']+'.md')).read_bytes(),before)
            j=g.load(self.p,g.PRIVATE+'/handoffs/'+result['id']+'.json')
            self.assertEqual(j['status'],'LOCAL_READBACK_PASS');self.assertEqual(j['cloud'],'NOT_VERIFIED')
    def test_handoff_competing_edit_during_backup_is_preserved(self):
        f=self.fixture;f.file(self.m,'docs/new.md',b'body');f.setpaths(['docs/new.md']);original=g.atomic
        def competing(root,rel,data):
            original(root,rel,data)
            if '/backups/handoff-' in rel:f.file(self.m,g.PRODUCT,b'external writer content')
        with patch.object(g,'atomic',competing):
            with self.assertRaisesRegex(g.Stop,'DESTINATION_CHANGED'):g.handoff(f.args(direction='inbound',summary=str(f.summary)))
        self.assertEqual((self.m/g.PRODUCT).read_bytes(),b'external writer content')
    def test_handoff_write_failure_keeps_backup_and_journal(self):
        f=self.fixture;before=(self.m/g.PRODUCT).read_bytes();f.file(self.m,'docs/new.md',b'body');f.setpaths(['docs/new.md'])
        with patch.object(g,'transfer',side_effect=OSError('simulated disk failure')):
            with self.assertRaises(OSError):g.handoff(f.args(direction='inbound',summary=str(f.summary)))
        js=list((self.p/g.PRIVATE/'handoffs').glob('*.json'));self.assertEqual(len(js),1)
        j=json.loads(js[0].read_text());self.assertEqual(j['status'],'PARTIAL_STOPPED')
        self.assertEqual((self.p/j['backup']).read_bytes(),before)

class GitProtectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.p=self.root/'p';self.p.mkdir();self.m=self.root/'m';self.m.mkdir()
        subprocess.run(['git','init','-q',str(self.p)],check=True)
        self.a=argparse.Namespace(project=str(self.p),mirror=str(self.m),product_handoff=g.PRODUCT,engineering_handoff=g.ENGINEERING,protect_private=True)
    def tearDown(self):self.tmp.cleanup()
    def test_missing_rule_without_optin_stops_before_private_creation(self):
        self.a.protect_private=False
        with self.assertRaisesRegex(g.Stop,'EXCLUSION_REQUIRED'):g.init(self.a)
        self.assertFalse((self.p/g.PRIVATE).exists());self.assertFalse((self.m/g.MARKER).exists())
    def test_append_preserves_rules_and_git_add_excludes_private(self):
        old=b'# Existing\r\nkeep-cache/\r\n';(self.p/'.gitignore').write_bytes(old)
        config=(self.p/'.git/config').read_bytes();g.init(self.a)
        self.assertTrue((self.p/'.gitignore').read_bytes().startswith(old))
        self.assertEqual((self.p/'.git/config').read_bytes(),config)
        (self.p/'public.md').write_text('public')
        subprocess.run(['git','-C',str(self.p),'add','.'],check=True)
        tracked=subprocess.check_output(['git','-C',str(self.p),'ls-files','-z'])
        self.assertNotIn(b'.gpt-drive-codex/',tracked);self.assertIn(b'public.md',tracked)
        self.assertEqual(g.doctor(self.a)['private_git_exclusion']['status'],'IGNORED')
    def test_already_effectively_ignored_does_not_touch_gitignore(self):
        (self.p/'.gitignore').write_bytes(b'/.gpt-drive-codex/\n# original\n');before=(self.p/'.gitignore').read_bytes();inode=(self.p/'.gitignore').stat().st_ino
        g.init(self.a);g.init(self.a)
        self.assertEqual((self.p/'.gitignore').read_bytes(),before);self.assertEqual((self.p/'.gitignore').stat().st_ino,inode)
    def test_tracked_private_state_requires_human_no_index_cleanup(self):
        private=self.p/g.PRIVATE;private.mkdir();(private/'old.json').write_text('{}')
        subprocess.run(['git','-C',str(self.p),'add',g.PRIVATE],check=True)
        before=subprocess.check_output(['git','-C',str(self.p),'ls-files','-z'])
        with self.assertRaisesRegex(g.Stop,'TRACKED_PRIVATE'):g.init(self.a)
        self.assertEqual(subprocess.check_output(['git','-C',str(self.p),'ls-files','-z']),before)
        self.assertFalse((self.m/g.MARKER).exists())
    def test_negation_is_not_mistaken_for_protection(self):
        (self.p/'.gitignore').write_text('/.gpt-drive-codex/\n!/.gpt-drive-codex/\n')
        self.assertEqual(g.git_exclusion(self.p)['status'],'MISSING');g.init(self.a)
        self.assertEqual(g.git_exclusion(self.p)['status'],'IGNORED')
    def test_doctor_detects_removed_exclusion(self):
        g.init(self.a);(self.p/'.gitignore').write_text('# removed by user\n')
        self.assertEqual(g.doctor(self.a)['status'],'PRIVATE_GIT_EXCLUSION_ATTENTION')
    def test_non_git_requires_durable_rule_for_future_init(self):
        p=self.root/'plain';p.mkdir()
        self.assertEqual(g.git_exclusion(p)['status'],'MISSING')
        g.protect_private(p,True)
        self.assertEqual(g.git_exclusion(p)['status'],'ROOT_RULE_PRESENT_NO_GIT')
        subprocess.run(['git','init','-q',str(p)],check=True)
        self.assertEqual(g.git_exclusion(p)['status'],'IGNORED')

if __name__=='__main__':unittest.main()
