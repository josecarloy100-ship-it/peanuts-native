"""peanuts/scripts/bisect_commits.py (I75): the assisted bisect on a fake device and a fake repo — no phone, no APK build, no adb.

Checks the decision (worse_than on both metric kinds, the median of the reps), the halving walk of bisect() (the reference is the oldest commit; a
build that fails mid-range counts as bad; a clean range is clean), the report files and the exit codes, the resume of a finished run, and the dry run —
against a FakeRunner that answers the same handful of calls (install, add_game, run_scenario, uninstall) and a fake git repo in a temp folder with real
commits whose fps drops at a known one.
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / 'peanuts/scripts/bisect_commits.py'
spec = importlib.util.spec_from_file_location('bisect_commits', SCRIPT)
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)

TITLE = '040074A01BF12000'


def synth_log(fps, n=20, seed=1, title=TITLE):
    """A master-*.jsonl the way MasterTelemetry writes it (as in test_ab_compare.py)."""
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


class FakeRunner:
    """The device, in a temp folder: install/add_game/run_scenario/uninstall, answered from the local disk.

    The "phone" runs the scenario at the fps the fake repo's commit says (the fake git's commit message carries it: "fps 60" or "fps 30"), so the
    bisect has something to find. broken=True makes every run fail (no log); broken_commits names the commits that fail to build (run_scenario never
    runs for them)."""

    def __init__(self, root, fps_of, broken=(), broken_commits=(), repo=None):
        self.root = Path(root)
        self.fps_of = fps_of            # commit -> fps
        self.broken = set(broken)       # commits whose run produces no log
        self.broken_commits = set(broken_commits)
        self.repo = repo                # o repo de teste: os worktrees saem dele (git worktree add)
        self.installed = []
        self.added = []
        self.uninstalled = []
        self.launches = 0
        self.shas = {}

    def wait(self, timeout=60):
        pass

    def install(self, apk):
        self.installed.append(str(apk))

    def add_game(self, game):
        self.added.append(game)

    def uninstall(self):
        self.uninstalled.append('x')

    def run_scenario(self, ctx, seconds, boot_timeout, outdir, tag):
        sha = ctx.get('commit')   # o runner de teste põe o SHA do passo no ctx
        if sha in self.broken_commits:
            raise bs.BisectError(f'{tag}: build falhou (fake)', 2)
        if sha in self.broken:
            raise bs.BisectError(f'{tag}: nenhum master-*.jsonl novo', 2)
        fps = self.fps_of.get(sha, 60)
        self.launches += 1
        log = Path(outdir) / f'{sha}.jsonl'
        log.write_text(synth_log(fps, seed=self.launches), encoding='utf-8')
        return log


class _Clock:
    def __init__(self):
        self.t = 100000.0

    def monotonic(self):
        self.t += 2.5
        return self.t


def run_main(argv, root, fake=None, which='/usr/bin/adb', cwd=None):
    out, err = io.StringIO(), io.StringIO()
    factory = lambda args, ctx: (fake if fake is not None else FakeRunner(root, {}))

    def fake_build(commit, workdir, out_apk, **kw):
        """O build de teste: o "APK" é um arquivo com o SHA do commit; um commit em broken_commits não builda."""
        broken = {bs.short(b) for b in (getattr(fake, 'broken_commits', ()) or ())} if fake is not None else set()
        if bs.short(commit) in broken:
            raise bs.BisectError('build falhou (fake)', 2)
        Path(out_apk).parent.mkdir(parents=True, exist_ok=True)
        Path(out_apk).write_text(commit)
        return Path(out_apk)

    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(bs, 'build_apk', fake_build))
    stack.enter_context(mock.patch.object(bs, 'RUNNER_FACTORY', factory))
    stack.enter_context(mock.patch.object(bs, 'SLEEP', lambda s: None))
    stack.enter_context(mock.patch.object(bs.shutil, 'which', side_effect=lambda n: which if n == 'adb' else '/usr/bin/git'))
    stack.enter_context(mock.patch.object(bs.time, 'monotonic', _Clock().monotonic))
    if cwd:
        stack.enter_context(mock.patch.object(bs.os, 'getcwd', return_value=str(cwd)))
    stack.enter_context(contextlib.redirect_stdout(out))
    stack.enter_context(contextlib.redirect_stderr(err))
    with stack:
        rc = bs.main(argv)
    return rc, out.getvalue(), err.getvalue()


class FakeRepo:
    """A git repo in a temp folder with N commits, each with a message "fps <n>" (the fps the fake phone runs at)."""

    def __init__(self, root, fpss):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.FPS = list(fpss)
        self.shas = []
        run = lambda *a: subprocess.run(['git'] + list(a), cwd=self.root, capture_output=True, text=True, check=True)
        run('init', '-q', '-b', 'main')
        run('config', 'user.email', 't@t')
        run('config', 'user.name', 't')
        (self.root / 'f.txt').write_text('x')
        run('add', 'f.txt')
        for fps in fpss:
            run('commit', '-q', '--allow-empty', '-m', f'fps {fps}')
            self.shas.append(subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=self.root, capture_output=True, text=True, check=True).stdout.strip())

    def commits(self):
        return list(self.shas)

    def fps_of(self):
        return {sha: fps for sha, fps in zip(self.shas, self.FPS)}


class Decision(unittest.TestCase):
    def test_worse_than_both_kinds(self):
        self.assertTrue(bs.worse_than(60, 50, 'present_fps_mean', 10))       # fps: 50 < 60*0.9
        self.assertFalse(bs.worse_than(60, 55, 'present_fps_mean', 10))     # 55 > 54
        self.assertTrue(bs.worse_than(60, 53.9, 'present_fps_mean', 10))
        self.assertFalse(bs.worse_than(60, 54.1, 'present_fps_mean', 10))
        self.assertTrue(bs.worse_than(30, 34, 'p95_ms_worst', 10))          # p95: 34 > 33
        self.assertFalse(bs.worse_than(30, 32, 'p95_ms_worst', 10))
        self.assertFalse(bs.worse_than(60, None, 'present_fps_mean', 10))
        with self.assertRaises(bs.BisectError):
            bs.worse_than(60, 50, 'nao_existe', 10)

    def test_env_text(self):
        self.assertEqual(bs.env_text('abc123-1', ''), '# gravado por peanuts/scripts/bisect_commits.py (I75): abc123-1\n')
        self.assertEqual(bs.env_text('abc123-1', '15:A*38/2'),
                         '# gravado por peanuts/scripts/bisect_commits.py (I75): abc123-1\nDM_KEYS=15:A*38/2\n')

    def test_median(self):
        self.assertEqual(bs.median([3, 1, 2]), 2)
        self.assertEqual(bs.median([4, 1, 3, 2]), 2.5)
        self.assertIsNone(bs.median([]))
        self.assertEqual(bs.median([None, 5]), 5)

class BisectWalk(unittest.TestCase):
    def run_walk(self, fps_list, metric='present_fps_mean', worse=10):
        """bisect() over a fake list of commits with the given fps; run_commit answers from the list."""
        commits = [f'c{i}' for i in range(len(fps_list))]
        calls = []
        by = dict(zip(commits, fps_list))

        def run(commit):
            calls.append(commit)
            return {'ok': True, 'value': by[commit], 'error': None}

        steps, verdict, first_bad, good = bs.bisect(commits, run, metric, worse)
        return commits, calls, steps, verdict, first_bad, good

    def test_clean_range(self):
        commits, calls, steps, verdict, fb, good = self.run_walk([60, 60, 60, 60, 60])
        self.assertEqual(verdict, 'clean')
        self.assertIsNone(fb)
        self.assertEqual(good, commits[-1])
        self.assertLessEqual(len(calls), 5)

    def test_first_commit_is_the_reference(self):
        # the oldest commit is always run first, whatever the rest does
        commits, calls, steps, verdict, fb, good = self.run_walk([60, 30, 30, 30, 30])
        self.assertEqual(calls[0], commits[0])
        self.assertEqual(verdict, 'found')
        self.assertEqual(fb, commits[1])   # c4 (30) bad → hi=4; c2 (30) bad → hi=2; c1 (30) bad → hi=1; lo=0, hi=1

    def test_halving_finds_the_dropped_commit(self):
        # fps drops at index 3: the bisect narrows to it without running every commit
        commits, calls, steps, verdict, fb, good = self.run_walk([60, 60, 60, 30, 30, 30, 30])
        self.assertEqual(verdict, 'found')
        self.assertEqual(fb, commits[3])
        self.assertEqual(good, commits[2])
        self.assertLess(len(calls), len(commits), 'the walk is not a linear scan')

    def test_a_good_newest_commit_means_clean(self):
        # the newest commit is run second: if it did not worsen, the range is clean
        # even when a middle commit did (the bisect's monotonicity assumption)
        commits, calls, steps, verdict, fb, good = self.run_walk([60, 30, 60, 60])
        self.assertEqual(verdict, 'clean')
        self.assertIsNone(fb)
        self.assertEqual(good, commits[-1])
        self.assertEqual(calls[:2], [commits[0], commits[-1]])

    def test_a_failed_build_counts_as_bad(self):
        # the walk lands on c3 (the drop) and c3 does not build: it is the first suspect
        commits = [f'c{i}' for i in range(7)]
        fps = [60, 60, 60, 30, 30, 30, 30]
        by = dict(zip(commits, fps))
        calls = []

        def run(commit):
            calls.append(commit)
            if commit == commits[3]:
                return {'ok': False, 'value': None, 'error': 'build falhou'}
            return {'ok': True, 'value': by[commit], 'error': None}

        steps, verdict, fb, good = bs.bisect(commits, run, 'present_fps_mean', 10)
        self.assertEqual(verdict, 'found')
        self.assertEqual(fb, commits[3])
        self.assertEqual(good, commits[2])
        self.assertFalse(next(s for s in steps if s['commit'] == commits[3])['ok'])

    def test_reference_failing_is_stuck(self):
        commits = [f'c{i}' for i in range(5)]

        def run(commit):
            return {'ok': False, 'value': None, 'error': 'build falhou'} if commit == commits[0] else {'ok': True, 'value': 60, 'error': None}

        steps, verdict, fb, good = bs.bisect(commits, run, 'present_fps_mean', 10)
        self.assertEqual(verdict, 'stuck')
        self.assertEqual(fb, commits[0])

    def test_empty(self):
        steps, verdict, fb, good = bs.bisect([], lambda c: {'ok': True, 'value': 60}, 'present_fps_mean', 10)
        self.assertEqual((verdict, fb, good), ('clean', None, None))


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = FakeRepo(self.tmp / 'repo', [60, 60, 60, 30, 30, 30, 30])
        self.fps_of = self.repo.fps_of()
        self.fake = FakeRunner(self.tmp / 'dev', self.fps_of)
        self.out = self.tmp / 'out'
        self.frm = self.repo.shas[0]
        self.to = self.repo.shas[-1]
        self.base = ['--title', TITLE, '--game', '/storage/emulated/0/Switch2/Game',
                     '--from', self.frm, '--to', self.to, '--seconds', '5', '--boot-timeout', '10',
                     '--out', str(self.out), '--workdir', str(self.tmp / 'work')]
        self.cwd = self.repo.root   # o git do main() roda no repo de teste

    def tearDown(self):
        self._tmp.cleanup()

    def test_finds_the_commit_and_writes_the_report(self):
        rc, out, err = run_main(self.base, self.tmp, fake=self.fake, cwd=self.cwd)
        self.assertEqual(rc, 3, err)
        self.assertIn('primeiro suspeito', out)
        rep = json.loads((self.out / 'report.json').read_text())
        self.assertEqual(rep['verdict'], 'found')
        self.assertEqual(rep['first_bad'], self.repo.shas[3])
        self.assertEqual(rep['good'], self.repo.shas[2])
        self.assertIn('primeiro suspeito', (self.out / 'report.md').read_text())
        self.assertTrue((self.out / 'report.md').is_file())
        self.assertTrue((self.out / 'steps.tsv').is_file())
        tsv = (self.out / 'steps.tsv').read_text()
        self.assertIn('present_fps_mean', tsv)
        # the phone ran the reference and the walk, not every commit
        self.assertLess(self.fake.launches, len(self.repo.shas))
        # every run installed and added the game; the APKs were removed (no --keep-apks)
        self.assertEqual(len(self.fake.installed), self.fake.launches)
        self.assertEqual(len(self.fake.added), self.fake.launches)
        self.assertEqual(len(self.fake.uninstalled), self.fake.launches)

    def test_clean_range_is_exit_0(self):
        repo = FakeRepo(self.tmp / 'repo2', [60, 60, 60, 60])
        fps = repo.fps_of()
        fake = FakeRunner(self.tmp / 'dev2', fps)
        fake.shas = dict(zip([bs.short(s) for s in repo.shas], repo.shas))
        rc, out, err = run_main(self.base[:-2] + ['--from', repo.shas[0], '--to', repo.shas[-1], '--out', str(self.tmp / 'out2'),
                                                  '--workdir', str(self.tmp / 'work2')], self.tmp, fake=fake, cwd=repo.root)
        self.assertEqual(rc, 0, err)
        rep = json.loads((self.tmp / 'out2' / 'report.json').read_text())
        self.assertEqual(rep['verdict'], 'clean')

    def test_resume_skips_what_ran(self):
        rc, out, err = run_main(self.base + ['--out', str(self.out)], self.tmp, fake=self.fake, cwd=self.cwd)
        self.assertEqual(rc, 3, err)
        rep_path = self.out / 'report.json'
        rep = json.loads(rep_path.read_text())
        ran_first = self.fake.launches
        # a second run with --resume: the steps of the report are kept, the missing ones run
        fake2 = FakeRunner(self.tmp / 'dev3', self.fps_of)
        fake2.shas = dict(zip([bs.short(s) for s in self.repo.shas], self.repo.shas))
        rc2, out2, err2 = run_main(self.base + ['--resume', str(rep_path), '--out', str(self.out)], self.tmp, fake=fake2, cwd=self.cwd)
        self.assertEqual(rc2, 3, err2)
        rep2 = json.loads(rep_path.read_text())
        self.assertEqual(len(rep2['steps']), len(rep['steps']))
        self.assertEqual(fake2.launches, 0, 'the resume ran nothing: every commit already had a step')

    def test_dry_run_touches_nothing(self):
        rc, out, err = run_main(self.base + ['--dry-run'], self.tmp, fake=self.fake, cwd=self.cwd)
        self.assertEqual(rc, 0, err)
        self.assertIn('plano', out)
        self.assertIn('git worktree add', out)
        self.assertIn('-PnxAppId=bs-', out)
        self.assertEqual(self.fake.installed, [])
        self.assertFalse(self.out.exists())

    def test_empty_range_is_exit_1(self):
        rc, out, err = run_main(self.base[:-2] + ['--from', self.to, '--to', self.to, '--out', str(self.tmp / 'out3')], self.tmp, fake=self.fake, cwd=self.cwd)
        self.assertEqual(rc, 1)
        self.assertIn('não tem commits', err)

    def test_bad_metric_is_exit_1(self):
        rc, out, err = run_main(self.base + ['--metric', 'nao_existe'], self.tmp, fake=self.fake, cwd=self.cwd)
        self.assertEqual(rc, 1)
        self.assertIn('métrica', err)

    def test_missing_adb_is_exit_1(self):
        rc, out, err = run_main(self.base, self.tmp, fake=self.fake, which=None, cwd=self.cwd)
        self.assertEqual(rc, 1)
        self.assertIn('adb', err)

    def test_a_failed_reference_is_exit_2(self):
        # --from fica de fora (como no git): a referência é o primeiro commit DO INTERVALO, shas[1]
        fake = FakeRunner(self.tmp / 'dev4', self.fps_of, broken_commits=[self.repo.shas[1]])
        fake.shas = dict(zip([bs.short(s) for s in self.repo.shas], self.repo.shas))
        rc, out, err = run_main(self.base + ['--out', str(self.tmp / 'out4')], self.tmp, fake=fake, cwd=self.cwd)
        self.assertEqual(rc, 2)
        self.assertIn('referência', err)

    def test_a_crashed_run_counts_as_bad(self):
        fake = FakeRunner(self.tmp / 'dev5', self.fps_of, broken=[self.repo.shas[4]])
        fake.shas = dict(zip([bs.short(s) for s in self.repo.shas], self.repo.shas))
        rc, out, err = run_main(self.base + ['--out', str(self.tmp / 'out5')], self.tmp, fake=fake, cwd=self.cwd)
        self.assertEqual(rc, 3, err)
        rep = json.loads((self.tmp / 'out5' / 'report.json').read_text())
        self.assertEqual(rep['verdict'], 'found')
        self.assertIn(rep['first_bad'], self.repo.shas[3:])


class Docs(unittest.TestCase):
    def test_testing_md_documents_the_bisect(self):
        testing = (REPO / 'android/TESTING.md').read_text(encoding='utf-8')
        self.assertIn('## Which commit made it worse (bisect)', testing)
        self.assertIn('bisect_commits.py', testing)
        self.assertIn('--resume', testing)
        ideas = (REPO / 'peanuts/docs/IDEAS.md').read_text(encoding='utf-8')
        self.assertIn('bisect_commits.py', ideas)


if __name__ == '__main__':
    unittest.main()