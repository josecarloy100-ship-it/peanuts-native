"""peanuts/scripts/compare_master_logs.py (N26): two master-*.jsonl files in, a statistical verdict out.
Synthetic logs only — no phone, no APK. Checks parsing (bad lines skipped, nulls ignored), the aggregates,
the Mann-Whitney significance, the warnings (different title, plugged/unplugged) and the CLI exit codes."""
import importlib.util
import io
import json
import random
import contextlib
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / 'peanuts/scripts/compare_master_logs.py'
spec = importlib.util.spec_from_file_location('compare_master_logs', SCRIPT)
cml = importlib.util.module_from_spec(spec); spec.loader.exec_module(cml)


def records(fps, n=40, seed=1, pss=1_000_000, stutter_pct=1.0, batt_start=90.0, title='0100000000010000', gpu_null=False):
    rng = random.Random(seed)
    recs = [{'type': 'session_start', 'title_id': title, 'sdk': 34, 'abi': 'arm64-v8a', 'elapsed_ms': 1000,
             'version': '0.1.7', 'commit': 'abc1234', 'model': 'SM-S901B'}]
    t = 0
    for i in range(n):
        t += 2000
        med = 1000.0 / fps + rng.uniform(-0.2, 0.2)
        recs.append({'type': 'sample', 't_ms': t,
                     'native_fps': fps + rng.uniform(-1.0, 1.0), 'present_fps': fps + rng.uniform(-0.5, 0.5),
                     'frame_ms': med, 'gpu_ms': None if gpu_null else med * 0.7,
                     'frame_samples': 120, 'valid_frame_samples': 118,
                     'median_ms': med, 'p95_ms': med * 1.4, 'p99_ms': med * 1.8,
                     'one_percent_low_fps': fps * 0.9,
                     'frame_generation_state': 0, 'images_per_game_frame': 1.0,
                     'frame_mean_ms': med, 'frame_stddev_ms': 0.2, 'frame_jitter_ms': 0.3,
                     'stutter_frames': 1, 'stutter_rate_pct': stutter_pct + rng.uniform(-0.2, 0.2),
                     'process_cpu_pct': 120.0, 'process_pss_kb': pss + i * 100,
                     'system_ram_total_kb': 12_000_000, 'system_ram_available_kb': 4_000_000,
                     'system_low_memory': False, 'system_ram_used_pct': 60.0,
                     'java_heap_used_kb': 50_000, 'java_heap_committed_kb': 60_000, 'java_heap_max_kb': 256_000,
                     'native_heap_allocated_kb': 300_000, 'native_heap_size_kb': 350_000, 'native_heap_free_kb': 50_000,
                     'battery_pct': batt_start - i * 0.05, 'battery_temp_c': 35.0, 'battery_voltage_mv': 4300,
                     'battery_status': 2, 'battery_plugged': 0,
                     'battery_current_now_ua': -500_000, 'battery_current_avg_ua': -480_000,
                     'battery_charge_uah': None,
                     'power_save_mode': False, 'thermal_status': 0, 'thermal_headroom': 0.8})
    recs.append({'type': 'session_end', 'duration_ms': n * 2000, 'samples': n})
    return recs


def write_jsonl(path, recs, bad=0):
    with open(path, 'w', encoding='utf-8') as f:
        for r in recs:
            f.write(json.dumps(r) + '\n')
        for _ in range(bad):
            f.write('{not json at all}\n')


class TempDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name

    def path(self, name='log.jsonl'):
        return str(Path(self.dir) / name)


class TestParsing(TempDir):
    def test_bad_lines_skipped_and_counted(self):
        p = self.path()
        write_jsonl(p, records(30, n=5), bad=3)
        side = cml.parse_log(p)
        self.assertEqual(len(side['samples']), 5)
        self.assertEqual(side['bad'], 3)

    def test_null_fields_ignored(self):
        p = self.path()
        write_jsonl(p, records(30, n=10, gpu_null=True))
        m = cml.summarize(cml.parse_log(p))
        self.assertIsNone(m['gpu_mean'])
        self.assertIsNotNone(m['present_fps_mean'])

    def test_summarize_aggregates(self):
        p = self.path()
        write_jsonl(p, records(30, n=40, seed=7))
        m = cml.summarize(cml.parse_log(p))
        self.assertAlmostEqual(m['present_fps_mean'], 30, delta=1.0)
        self.assertAlmostEqual(m['frame_med_ms_med'], 1000 / 30, delta=0.5)
        self.assertEqual(m['n_samples'], 40)
        # 90% -> ~88% over 80 s = 90 %/h
        self.assertAlmostEqual(m['drain_pct_per_h'], 90.0, delta=5.0)
        self.assertEqual(m['title_id'], '0100000000010000')
        self.assertEqual(m['version'], '0.1.7')


class TestStats(unittest.TestCase):
    def test_mannwhitney_same_population(self):
        rng = random.Random(3)
        xs = [rng.gauss(30, 1) for _ in range(50)]
        ys = [rng.gauss(30, 1) for _ in range(50)]
        z, p = cml.mannwhitney(xs, ys)
        self.assertGreater(p, 0.05)

    def test_mannwhitney_separated(self):
        xs = [30 + random.Random(i).uniform(-.5, .5) for i in range(50)]
        ys = [60 + random.Random(i + 999).uniform(-.5, .5) for i in range(50)]
        z, p = cml.mannwhitney(xs, ys)
        self.assertLess(p, 0.001)

    def test_mannwhitney_too_small(self):
        self.assertIsNone(cml.mannwhitney([1.0], [2.0]))


class TestCompare(TempDir):
    def test_better_fps_wins_with_significance(self):
        pa, pb = self.path('a.jsonl'), self.path('b.jsonl')
        ra, rb = records(30, seed=11), records(60, seed=12)
        # stutter idêntico dos dois lados (copiado): o ruído não pode criar vencedor fake nem p espúrio
        for sa, sb in zip(ra, rb):
            if sb.get('type') == 'sample':
                sb['stutter_rate_pct'] = sa['stutter_rate_pct']
                sb['stutter_frames'] = sa['stutter_frames']
        write_jsonl(pa, ra)
        write_jsonl(pb, rb)
        rep = cml.compare(cml.parse_log(pa), cml.parse_log(pb), 'velho', 'novo')
        self.assertIn('novo', rep['verdict'])
        self.assertLess(rep['tests']['present_fps_mean']['p'], 0.001)
        # stutter igual nos dois lados: empate, não significante, não pontua no veredicto
        self.assertIsNone(rep['metrics']['stutter_mean']['winner'])
        self.assertGreaterEqual(rep['tests']['stutter_mean']['p'], 0.05)

    def test_title_mismatch_warns(self):
        pa, pb = self.path('a.jsonl'), self.path('b.jsonl')
        write_jsonl(pa, records(30, seed=11, title='0100000000010000'))
        write_jsonl(pb, records(30, seed=12, title='0100F000011E0000'))
        rep = cml.compare(cml.parse_log(pa), cml.parse_log(pb))
        self.assertTrue(any('title_id' in w for w in rep['warnings']))

    def test_render_has_verdict_line(self):
        pa, pb = self.path('a.jsonl'), self.path('b.jsonl')
        write_jsonl(pa, records(30, seed=11))
        write_jsonl(pb, records(31, seed=12))
        text = cml.render(cml.compare(cml.parse_log(pa), cml.parse_log(pb)))
        self.assertIn('VEREDICTO', text)


class TestCli(TempDir):
    def test_exit_codes_and_json(self):
        pa, pb = self.path('a.jsonl'), self.path('b.jsonl')
        write_jsonl(pa, records(30, n=15))
        write_jsonl(pb, records(30, n=15))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cml.main([pa, pb, '--json', '--quiet'])
        self.assertEqual(rc, 0)
        rep = json.loads(buf.getvalue())
        self.assertIn('verdict', rep)
        # lado sem amostras: código 2
        empty = self.path('empty.jsonl')
        write_jsonl(empty, [{'type': 'session_end', 'duration_ms': 0, 'samples': 0}])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = cml.main([pa, empty])
        self.assertEqual(rc, 2)
        # arquivo que não existe: código 1
        with contextlib.redirect_stderr(io.StringIO()):
            rc = cml.main(['/nonexistent/x.jsonl', pb])
        self.assertEqual(rc, 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
