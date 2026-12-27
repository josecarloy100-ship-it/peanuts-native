"""peanuts/scripts/ab_compare.py (C21): the A/B runner on a fake device — no phone, no APK, no adb.

Checks the config parsing (label, keys, protected keys, DM_KEYS refusal), the env file content,
the run pooling for the comparator, the interleaved run order, the backup/restore of the
device's env-<title>.txt, the report files, and the exit codes — against a FakeDevice that
speaks the same handful of adb calls through AdbDevice's shell/push/pull/exec_out.
"""
import importlib.util
import json
import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / 'peanuts/scripts/ab_compare.py'
spec = importlib.util.spec_from_file_location('ab_compare', SCRIPT)
ab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ab)

PKG = 'dev.nxnative.android'
TITLE = '040074A01BF12000'
REMOTE_FILES = f'/storage/emulated/0/Android/data/{PKG}/files'
REMOTE_LOGS = REMOTE_FILES + '/logs'
REMOTE_ENV = REMOTE_FILES + f'/env-{TITLE}.txt'


def synth_log(fps, n=30, seed=1, title=TITLE):
    """A master-*.jsonl the way MasterTelemetry writes it: session_start + samples every 2 s."""
    import random
    rng = random.Random(seed)
    recs = [{'type': 'session_start', 'title_id': title, 'sdk': 34, 'abi': 'arm64-v8a', 'elapsed_ms': 1000,
             'version': '0.1.7', 'commit': 'abc1234', 'model': 'FakePhone'}]
    t = 0
    for i in range(n):
        t += 2000
        med = 1000.0 / fps + rng.uniform(-0.2, 0.2)
        recs.append({'type': 'sample', 't_ms': t,
                     'native_fps': fps + rng.uniform(-1.0, 1.0), 'present_fps': fps + rng.uniform(-0.5, 0.5),
                     'median_ms': med, 'p95_ms': med * 1.4, 'one_percent_low_fps': fps * 0.9,
                     'stutter_rate_pct': 1.0 + rng.uniform(-0.2, 0.2),
                     'process_cpu_pct': 120.0, 'process_pss_kb': 1_000_000 + i * 100,
                     'gpu_ms': med * 0.7, 'thermal_status': 0, 'thermal_headroom': 0.5,
                     'battery_pct': 90.0 - i * 0.01, 'battery_plugged': False})
    return '\n'.join(json.dumps(r) for r in recs) + '\n'


class FakeDevice(ab.AdbDevice):
    """The device, in a temp folder: the same shell/push/pull/exec_out, answered from the local disk.

    The "game" (am start) writes a master log whose fps depends on the env file just pushed:
    with DM_FPS_BENCH=60 it runs at 60, else at 30 — so the two sides of the A/B differ and
    the comparison has something to say. am_nogame makes the start produce no log at all.
    """

    def __init__(self, root):
        super().__init__(None, dry=False)
        self.root = Path(root)
        self.logs_dir = self._local(REMOTE_LOGS)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.env_path = self._local(REMOTE_ENV)
        self.calls = []
        self.launches = 0
        self.am_nogame = False
        self.running = False

    def _local(self, remote):
        assert str(remote).startswith('/storage/emulated/0/Android/data/'), remote
        return self.root / str(remote)[len('/storage/emulated/0/Android/data/'):]

    def _remote(self, local):
        return '/storage/emulated/0/Android/data/' + str(Path(local))[len(str(self.root)) + 1:]

    def wait_for_device(self, timeout=60):
        self.calls.append(('wait-for-device',))

    @staticmethod
    def _quoted(cmd):
        """The first single-quoted token of a command (the paths AdbDevice quotes)."""
        parts = cmd.split("'")
        return parts[1] if len(parts) > 1 else cmd

    def shell(self, cmd, timeout=60):
        self.calls.append(('shell', cmd))
        if cmd.startswith('mkdir -p '):
            self._local(self._quoted(cmd)).mkdir(parents=True, exist_ok=True)
            return ''
        if cmd.startswith('ls -1 '):
            glob = cmd.split(' ', 2)[2].split(' 2>')[0]
            rel = glob[len('/storage/emulated/0/Android/data/'):]
            return '\n'.join(self._remote(p) for p in sorted(self.root.glob(rel)))
        if cmd.startswith('am force-stop'):
            self.running = False
            return ''
        if cmd.startswith('am start'):
            self.launches += 1
            self.running = True
            if self.am_nogame:
                return ''
            env_local = self.env_path
            fps = 60 if env_local.is_file() and 'DM_FPS_BENCH=60' in env_local.read_text() else 30
            self.launch_seq = getattr(self, 'launch_seq', 0) + 1
            log = self.logs_dir / f'master-{TITLE}-{1700000000000 + self.launch_seq}.jsonl'
            log.write_text(synth_log(fps, seed=self.launch_seq), encoding='utf-8')
            return ''
        if cmd.startswith('chmod '):
            return ''
        if cmd.startswith('test -e '):
            return 'y' if self._local(self._quoted(cmd)).exists() else ''
        if cmd.startswith('rm -f '):
            self._local(self._quoted(cmd)).unlink(missing_ok=True)
            return ''
        raise AssertionError(f'FakeDevice: unexpected shell command: {cmd}')

    def exec_out(self, cmd, timeout=60):
        self.calls.append(('exec-out', cmd))
        assert cmd.startswith('cat '), cmd
        p = self._local(cmd[4:].strip("'"))
        if not p.is_file():
            raise ab.AbError('cat: No such file', 1)
        return p.read_bytes()

    def push(self, local, remote):
        self.calls.append(('push', str(local), remote))
        shutil.copyfile(local, self._local(remote))

    def pull(self, remote, local):
        self.calls.append(('pull', remote, str(local)))
        src = self._local(remote)
        if not src.is_file():
            raise ab.AbError('pull: no such file', 1)
        shutil.copyfile(src, local)


class _Clock:
    """A monotonic clock that advances 2.5 s per call: the polling loop turns in test speed."""

    def __init__(self):
        self.t = 100000.0

    def monotonic(self):
        self.t += 2.5
        return self.t


def run_main(argv, root, fake=None, which='/usr/bin/adb'):
    """main() against the FakeDevice, with SLEEP neutralised and a fake clock; returns (rc, stdout, stderr).

    adb on PATH is faked too (which=None: the check fails as on a PC without platform-tools);
    the check is for the real device, and the factory replaces it.
    """
    out, err = io.StringIO(), io.StringIO()
    factory = lambda serial, dry: (fake if fake is not None else FakeDevice(root))
    with mock.patch.object(ab, 'DEVICE_FACTORY', factory), \
         mock.patch.object(ab, 'SLEEP', lambda s: None), \
         mock.patch.object(ab.shutil, 'which', return_value=which), \
         mock.patch.object(ab.time, 'monotonic', _Clock().monotonic), \
         contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = ab.main(argv)
    return rc, out.getvalue(), err.getvalue()


BASE = ['--title', TITLE, '--game', '/storage/emulated/0/Switch2/Game',
        '--config-a', 'base:', '--config-b', 'fast:DM_FPS_BENCH=60',
        '--seconds', '5', '--boot-timeout', '10']


class ParseConfig(unittest.TestCase):
    def test_label_and_keys(self):
        label, keys = ab.parse_config('chunk:DM_VK_CHUNK=1,DM_VK_ENC=0', 'A')
        self.assertEqual(label, 'chunk')
        self.assertEqual(keys, [('DM_VK_CHUNK', '1'), ('DM_VK_ENC', '0')])

    def test_no_label(self):
        label, keys = ab.parse_config('DM_FOO=1', 'B')
        self.assertEqual(label, 'B')
        self.assertEqual(keys, [('DM_FOO', '1')])

    def test_empty(self):
        label, keys = ab.parse_config('', 'A')
        self.assertEqual((label, keys), ('A', []))

    def test_label_only(self):
        label, keys = ab.parse_config('minhas configs:', 'A')
        self.assertEqual((label, keys), ('minhas configs', []))

    def test_duplicate_last_wins_first_position(self):
        _, keys = ab.parse_config('a:K=1,J=2,K=3', 'A')
        self.assertEqual(keys, [('K', '3'), ('J', '2')])

    def test_value_with_colon(self):
        _, keys = ab.parse_config('a:DM_CTL=cvari 100 2:extra', 'A')
        self.assertEqual(keys, [('DM_CTL', 'cvari 100 2:extra')])

    def test_value_without_label_holding_colon(self):
        # sem rótulo: antes do ":" tem "=" → não é rótulo, a chave leva o valor com ":"
        label, keys = ab.parse_config('DM_CTL=a:b', 'A')
        self.assertEqual((label, keys), ('A', [('DM_CTL', 'a:b')]))

    def test_rejects_missing_equal(self):
        with self.assertRaises(ab.AbError):
            ab.parse_config('a:SOethingElse', 'A')

    def test_rejects_protected(self):
        for k in ('DM_SAVE=/x', 'HOME=/y', 'DM_ROMFS=/z'):
            with self.assertRaises(ab.AbError):
                ab.parse_config(f'a:{k}', 'A')

    def test_rejects_dm_keys(self):
        with self.assertRaises(ab.AbError):
            ab.parse_config('a:DM_KEYS=15:A', 'A')

    def test_rejects_newline(self):
        with self.assertRaises(ab.AbError):
            ab.parse_config('a:K=1\nJ=2', 'A')


class EnvContent(unittest.TestCase):
    def test_lines_and_keys(self):
        text = ab.env_content('chunk', [('DM_VK_CHUNK', '1'), ('DM_VK_ENC', '0')], '15:A*38/2')
        self.assertIn('DM_VK_CHUNK=1\n', text)
        self.assertIn('DM_KEYS=15:A*38/2\n', text)
        self.assertTrue(text.startswith('# gravado por'))

    def test_no_keys_line_when_empty(self):
        text = ab.env_content('base', [], '')
        self.assertNotIn('DM_KEYS', text)


class PoolRuns(unittest.TestCase):
    def test_single_run_is_the_parse_itself(self):
        p = {'path': 'x.jsonl', 'start': {'title_id': TITLE}, 'samples': [{'t_ms': 2000}], 'pressure': [], 'end': None, 'bad': 0}
        self.assertIs(ab.pool_runs([p]), p)

    def test_pool_sums_and_concatenates(self):
        mk = lambda n, t0: {'path': f'n{n}.jsonl', 'start': {'v': n}, 'bad': n,
                            'samples': [{'t_ms': t0 + i} for i in (1, 2)], 'pressure': [],
                            'end': {'duration_ms': 100 * n}}
        pooled = ab.pool_runs([mk(1, 0), mk(2, 10)])
        self.assertEqual(len(pooled['samples']), 4)
        self.assertEqual(pooled['start'], {'v': 1})
        self.assertEqual(pooled['bad'], 3)
        self.assertEqual(pooled['end']['duration_ms'], 300)
        self.assertTrue(pooled['end']['synthetic'])

    def test_pool_without_ends_falls_back_to_samples(self):
        mk = lambda t: {'path': 'x', 'start': None, 'samples': [{'t_ms': t}], 'pressure': [], 'end': None, 'bad': 0}
        pooled = ab.pool_runs([mk(5000), mk(7000)])
        self.assertEqual(pooled['end']['duration_ms'], 12000)

    def test_empty(self):
        self.assertIsNone(ab.pool_runs([]))


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.dev = FakeDevice(self.tmp / 'dev')
        self.out = self.tmp / 'out'

    def tearDown(self):
        self._tmp.cleanup()

    def test_two_sides_one_run_each(self):
        rc, out, err = run_main(BASE + ['--out', str(self.out)], self.tmp, fake=self.dev)
        self.assertEqual(rc, 0, err)
        # the runs interleaved A then B, one each
        self.assertEqual(self.dev.launches, 2)
        # report files
        rep = json.loads((self.out / 'report.json').read_text())
        md = (self.out / 'report.md').read_text()
        self.assertEqual(len(rep['runs']), 2)
        self.assertIn('VEREDICTO', md)
        # side B ran with the 60 fps switch: the pooled comparison says B (label 'fast') wins on fps
        wins = rep['comparison']['wins']
        self.assertGreater(wins.get('fast', 0), wins.get('base', 0))
        # the env files of each run are kept beside the logs
        self.assertTrue((self.out / 'env-a-run1.txt').is_file())
        self.assertTrue((self.out / 'env-b-run1.txt').is_file())
        # no env-<title>.txt left on the device (there was none before)
        self.assertFalse(self.dev.env_path.exists())

    def test_runs_interleave_and_backup_is_restored(self):
        self.dev.env_path.write_text('DM_OVERLAY=1\n', encoding='utf-8')
        rc, out, err = run_main(BASE + ['--runs', '2', '--out', str(self.out)], self.tmp, fake=self.dev)
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.dev.launches, 4)
        order = [c[1] for c in self.dev.calls if c[0] == 'shell' and c[1].startswith('am start')]
        self.assertEqual(len(order), 4)
        # the user's env file is back, byte for byte
        self.assertEqual(self.dev.env_path.read_text(), 'DM_OVERLAY=1\n')
        # and its backup is in the output folder
        self.assertEqual((self.out / 'env-backup.txt').read_text(), 'DM_OVERLAY=1\n')
        rep = json.loads((self.out / 'report.json').read_text())
        self.assertEqual(len(rep['runs']), 4)
        self.assertEqual(rep['runs'][0]['side'], 'a')
        self.assertEqual(rep['runs'][1]['side'], 'b')
        self.assertEqual(rep['runs'][2]['side'], 'a')
        self.assertEqual(rep['runs'][3]['side'], 'b')

    def test_game_that_never_starts_is_exit_2(self):
        self.dev.am_nogame = True
        rc, out, err = run_main(BASE + ['--out', str(self.out)], self.tmp, fake=self.dev)
        self.assertEqual(rc, 2)
        self.assertIn('nenhum master', err)
        # the env file was still returned to the device (there was none: it is gone)
        self.assertFalse(self.dev.env_path.exists())

    def test_keep_going_survives_a_bad_run(self):
        # side B's game never writes a log on its second launch: --keep-going finishes with A2 vs B1
        real_shell = self.dev.shell
        launches = {'n': 0}

        def flaky(cmd, timeout=60):
            if cmd.startswith('am start'):
                launches['n'] += 1
                if launches['n'] == 4:   # the fourth start (B2): no log
                    self.dev.launches += 1
                    self.dev.running = True
                    return ''
            return real_shell(cmd, timeout=timeout)

        self.dev.shell = flaky
        rc, out, err = run_main(BASE + ['--runs', '2', '--keep-going', '--out', str(self.out)], self.tmp, fake=self.dev)
        self.assertEqual(rc, 0, err)
        rep = json.loads((self.out / 'report.json').read_text())
        self.assertEqual(sum(1 for r in rep['runs'] if r.get('error')), 1)
        self.assertEqual(sum(1 for r in rep['runs'] if not r.get('error')), 3)

    def test_dry_run_touches_nothing(self):
        rc, out, err = run_main(BASE + ['--dry-run', '--out', str(self.out)], self.tmp, fake=self.dev)
        self.assertEqual(rc, 0, err)
        self.assertIn('plano', out)
        self.assertIn('DM_FPS_BENCH=60', out)
        self.assertEqual(self.dev.calls, [])
        self.assertFalse(self.out.exists())

    def test_protected_key_in_config_is_exit_1(self):
        rc, out, err = run_main(['--title', TITLE, '--game', '/g', '--config-a', 'x:DM_SAVE=/s', '--out', str(self.out)], self.tmp, fake=self.dev)
        self.assertEqual(rc, 1)
        self.assertIn('protegida', err)

    def test_missing_adb_is_exit_1(self):
        rc, out, err = run_main(BASE + ['--out', str(self.out)], self.tmp, fake=self.dev, which=None)
        self.assertEqual(rc, 1)
        self.assertIn('adb', err)


if __name__ == '__main__':
    unittest.main(verbosity=2)