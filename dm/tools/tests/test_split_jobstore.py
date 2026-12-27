"""shader_split's per-job store (JobStore, keep_jobs, spill_scan): the phone's split was stopped by the low-memory killer at the same archive range three times
over (ONE PIECE ODYSSEY Deluxe: every rerun re-read the game's paks and died on the same job before reaching the rest; after three kills in one step the split
stopped, with most of its work lost). ScanCache resumes finished JOBS; this keeps the results themselves, one file per job, written as the scan goes, so a rerun
never opens the files the finished jobs belong to again. No game files needed."""
import contextlib
import io
import os
import pickle
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'dm/gfx/tools'))
_had = os.environ.get('DM_GAME'); os.environ['DM_GAME'] = '01007BB017812000'   # shader_split loads a profile at import; other tests expect no default game
import shader_split as ss
if _had is None: del os.environ['DM_GAME']
else: os.environ['DM_GAME'] = _had


def fake_scan(job):   # stands in for scan_file: a result that names its job
    return job[1], {job[1]: ('w', 'vs', b'c', b'k')}, set(), {}


class JobStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.d = str(self.tmp / 'jobs')
        self.jobs = [(str(self.tmp / f'f{i}'), f'f{i}') for i in range(10)]
        for path, _ in self.jobs: Path(path).write_bytes(b'x')   # the job's file: its size and time are in the store's key

    def test_a_stored_result_comes_back_without_reading_the_job_again(self):
        store = ss.JobStore(self.d)
        r = fake_scan(self.jobs[0])
        self.assertIsNone(store.get(self.jobs[0]), 'nothing stored yet')
        store.add(self.jobs[0], r)
        self.assertEqual(store.get(self.jobs[0]), r, 'the result reads back whole')
        # the job's file is gone: the key (its size and time) no longer matches, so the result is not taken — it is scanned again
        os.unlink(self.jobs[0][0])
        self.assertIsNone(store.get(self.jobs[0]), 'a job whose file is gone does not resume')

    def test_a_changed_file_is_scanned_again(self):
        store = ss.JobStore(self.d)
        store.add(self.jobs[0], fake_scan(self.jobs[0]))
        Path(self.jobs[0][0]).write_bytes(b'longer than before')   # the file changed: its size and time are in the key
        self.assertIsNone(store.get(self.jobs[0]), 'a changed file does not resume its old result')

    def test_a_cut_or_planted_file_is_dropped_not_taken(self):
        store = ss.JobStore(self.d)
        store.add(self.jobs[0], fake_scan(self.jobs[0]))
        p = store.path(store.key(self.jobs[0]))
        with open(p, 'wb') as f: f.write(pickle.dumps({'not': 'a scan result'}))   # a result that is not one
        self.assertIsNone(store.get(self.jobs[0]))
        self.assertFalse(os.path.isfile(p), 'the bad file is dropped, not kept')

    def test_a_result_that_is_not_a_tuple_of_four_is_dropped(self):
        store = ss.JobStore(self.d)
        p = store.path(store.key(self.jobs[0]))
        with open(p, 'wb') as f: f.write(pickle.dumps((1, 2, 3)))
        self.assertIsNone(store.get(self.jobs[0]))

    def test_keep_jobs_stores_each_finished_job_and_skips_what_is_there(self):
        store = ss.JobStore(self.d)
        calls = []
        def scan(job):
            calls.append(job)
            return fake_scan(job)
        with mock.patch.object(ss, 'scan_file', side_effect=scan), contextlib.redirect_stdout(io.StringIO()):
            first = ss.KeepJobs(store)(self.jobs[:4])
            self.assertEqual(len(calls), 4, 'every job scanned the first time')
            second = ss.KeepJobs(store)(self.jobs)
            self.assertEqual(len(calls), 10, 'the four kept jobs are not scanned again')
        self.assertEqual(first, [fake_scan(j) for j in self.jobs[:4]])
        self.assertEqual(second, [fake_scan(j) for j in self.jobs])

    def test_spill_scan_without_a_store_is_scan_batch(self):
        calls = []
        def scan(job):
            calls.append(job)
            return fake_scan(job)
        with mock.patch.object(ss, 'scan_file', side_effect=scan), mock.patch.object(ss, 'keep_jobs', return_value=None), contextlib.redirect_stdout(io.StringIO()):
            out = ss.unspill(ss.spill_scan(self.jobs[:3]))
        self.assertEqual(out, [fake_scan(j) for j in self.jobs[:3]])
        self.assertEqual(len(calls), 3)

    def test_spill_scan_stores_when_there_is_a_store(self):
        store = ss.JobStore(self.d)
        with mock.patch.object(ss, 'scan_file', side_effect=fake_scan), mock.patch.object(ss, 'keep_jobs', return_value=store), contextlib.redirect_stdout(io.StringIO()):
            out = ss.unspill(ss.spill_scan(self.jobs[:3]))
        self.assertEqual(out, [fake_scan(j) for j in self.jobs[:3]])
        for j in self.jobs[:3]: self.assertIsNotNone(store.get(j), 'every finished job is in the store')

    def test_keep_jobs_is_none_off_a_device(self):
        with mock.patch.dict(os.environ, {'PN_REUSE_DIR': ''}, clear=False):
            self.assertIsNone(ss.keep_jobs())
        with mock.patch.dict(os.environ, {'PN_REUSE_DIR': str(self.tmp), 'PN_REUSE': '0'}, clear=False):
            self.assertIsNone(ss.keep_jobs())
        with mock.patch.dict(os.environ, {'PN_REUSE_DIR': str(self.tmp)}, clear=False):
            store = ss.keep_jobs()
            self.assertIsInstance(store, ss.JobStore)
            self.assertTrue(store.ok)
            self.assertTrue(store.d.startswith(str(self.tmp)))

    def test_the_stores_of_other_tools_go(self):
        """keep_jobs puts this tools' results in jobs/<digest>: the folders of other tools (an app update's — several hundred MB each on a phone) are deleted, and
        the store this run makes is the one that stays"""
        jobs = self.tmp / 'ondevice' / 'split.scan' / 'jobs'
        old = jobs / '0123456789abcdef'; old.mkdir(parents=True); (old / 'dead.pkl').write_bytes(b'x')
        stray = jobs / 'stray.pkl'; stray.write_bytes(b'x')
        with mock.patch.dict(os.environ, {'PN_REUSE_DIR': str(self.tmp)}, clear=False):
            store = ss.keep_jobs()
        self.assertTrue(store.ok, 'the store is made')
        self.assertNotEqual(os.path.basename(store.d), '0123456789abcdef', 'this tools\' folder is its own digest\'s')
        self.assertFalse(old.exists(), 'the other tools\' store is deleted')
        self.assertFalse(stray.exists(), 'stray files in the jobs folder are deleted')
        self.assertTrue(store.d.startswith(str(jobs)), 'and the store is in the jobs folder')

    def test_a_folder_that_cannot_be_written_does_not_fail_the_split(self):
        blocker = self.tmp / 'blocker'; blocker.write_text('not a folder')
        with contextlib.redirect_stdout(io.StringIO()) as said:
            store = ss.JobStore(str(blocker / 'jobs'))
        self.assertFalse(store.ok, 'a store that cannot be made says so and goes off')
        self.assertIn('cannot keep', said.getvalue(), 'the split says the store is off, and goes on')
        with mock.patch.object(ss, 'scan_file', side_effect=fake_scan), contextlib.redirect_stdout(io.StringIO()):
            out = ss.KeepJobs(store)(self.jobs[:2])
        self.assertEqual(out, [fake_scan(j) for j in self.jobs[:2]], 'the jobs are still scanned')


class SplitStreamed(unittest.TestCase):
    """The whole split with the per-job store on (PN_REUSE_DIR) and the map streamed (mapout): the results are kept, the tables are the full split's, and a second
    run reads the kept results back without scanning again (its files are never opened)."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.rom = self.tmp / 'romfs'
        self.write('Shader/a.bnsh', bnsh(vs(1), ps(1)))
        self.write('Shader/pack.sarc', sarc([(b'b.bnsh', bnsh(vs(2), ps(2)))]))
        for i in range(8): self.write(f'Model/m{i:02}.bin', b'no shaders here %d' % i)
        self.main = self.tmp / 'main'; self.main.write_bytes(b'NSO0' + bytes(0x3c) + bytes(range(0x10, 0x20)) + bytes(0x100 - 0x50))

    def write(self, rel, data):
        p = self.rom / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)

    def split(self, name, reuse):
        out = self.tmp / name
        env = dict(os.environ, DM_GAME='01007BB017812000', J='1', DM_SPLIT_SELECTED='0',
                   DM_GAMES_DIR=str(self.tmp / 'profiles'), PN_REUSE_DIR=str(reuse), DM_SPLIT_RESUME=str(self.tmp / 'resume'))
        for k in ('DM_SPLIT_TARGETED', 'DM_SPLIT_FILES', 'DM_SPLIT_DIRECT'): env.pop(k, None)
        r = subprocess.run([sys.executable, REPO / 'dm/gfx/tools/shader_split.py', self.rom, self.main, out / 'pkg',
                            *[out / t for t in ('shader_map.tsv', 'shader_facts.tsv', 'shader_pairs.tsv', 'pso_pairs.tsv')]],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return out, r.stdout

    def test_the_streamed_tables_are_a_full_splits_and_a_rerun_keeps_them(self):
        reuse = self.tmp / 'reuse'
        out1, said1 = self.split('a', reuse)
        self.assertIn('scanned', said1, 'the first run says what it scanned')
        # the tables: the same a full split (no store) makes
        plain = self.tmp / 'plain'
        env = dict(os.environ, DM_GAME='01007BB017812000', J='1', DM_SPLIT_SELECTED='0', DM_GAMES_DIR=str(self.tmp / 'profiles'))
        for k in ('PN_REUSE_DIR', 'DM_SPLIT_RESUME', 'DM_SPLIT_TARGETED', 'DM_SPLIT_FILES', 'DM_SPLIT_DIRECT'): env.pop(k, None)
        r = subprocess.run([sys.executable, REPO / 'dm/gfx/tools/shader_split.py', self.rom, self.main, plain / 'pkg',
                            *[plain / t for t in ('shader_map.tsv', 'shader_facts.tsv', 'shader_pairs.tsv', 'pso_pairs.tsv')]],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for t in ('shader_map.tsv', 'shader_facts.tsv', 'shader_pairs.tsv', 'pso_pairs.tsv'):
            self.assertEqual((out1 / t).read_bytes(), (plain / t).read_bytes(), t)
        self.assertEqual(sorted(os.listdir(out1 / 'pkg')), sorted(os.listdir(plain / 'pkg')))
        for f in os.listdir(out1 / 'pkg'):
            self.assertEqual((out1 / 'pkg' / f).read_bytes(), (plain / 'pkg' / f).read_bytes(), f)
        # a second run with the same store: the kept results are read back, nothing is scanned
        out2, said2 = self.split('b', reuse)
        self.assertIn('already scanned', said2, 'the second run says what it resumed')
        self.assertIn('0 job(s) scanned', said2, 'the second run scans nothing')
        for t in ('shader_map.tsv', 'shader_facts.tsv', 'shader_pairs.tsv', 'pso_pairs.tsv'):
            self.assertEqual((out1 / t).read_bytes(), (out2 / t).read_bytes(), t)
        for f in os.listdir(out1 / 'pkg'):
            self.assertEqual((out1 / 'pkg' / f).read_bytes(), (out2 / 'pkg' / f).read_bytes(), f)


def vs(n): return stage(0x0461, n)
def ps(n): return stage(0x1462, n)

def stage(sph_type, n):
    code = bytearray(ss.GFX_MAGIC + bytes(0x2c)); code += struct.pack('<I', sph_type) + bytes(0x4c); code += bytes.fromhex('0f00000000000000') * 7 + struct.pack('<Q', n)
    ctl = bytearray(0x880); ctl[:4] = ss.CTL_MAGIC; struct.pack_into('<I', ctl, 0x20, 0x880); struct.pack_into('<I', ctl, 0x704, len(code))
    return bytes(ctl), bytes(code)

def bnsh(v, p):
    d = bytearray(0x300); d[:8] = b'BNSH\0\0\0\0'; d[0x60:0x64] = b'grsc'
    struct.pack_into('<IQ', d, 0x7c, 1, 0x100); struct.pack_into('<Q', d, 0x110, 0x140)
    for si, desc, (ctl, code) in ((0, 0x200, v), (4, 0x240, p)):
        struct.pack_into('<Q', d, 0x148 + 8 * si, desc)
        at = len(d); d += ctl + code
        struct.pack_into('<QQII', d, desc + 8, at, at + len(ctl), len(code), len(ctl))
    struct.pack_into('<I', d, 0x1c, len(d))
    return bytes(d)

def sarc(members):
    names = b''.join(n + b'\0' + bytes(-(len(n) + 1) % 4) for n, _ in members)
    sfat = b'SFAT' + struct.pack('<HHI', 0xc, len(members), 0x65)
    data, at, offs = b'', 0, []
    for n, m in members:
        offs.append(at); data += m + bytes(-len(m) % 0x100); at = len(data)
    noff = 0
    for (n, m), o in zip(members, offs):
        sfat += struct.pack('<IIII', 0, 0x01000000 | noff // 4, o, o + len(m)); noff += len(n) + 1 + (-(len(n) + 1) % 4)
    head = 0x14 + len(sfat) + 8 + len(names); doff = (head + 0xff) & ~0xff
    d = b'SARC' + struct.pack('<HHII', 0x14, 0xfeff, doff + len(data), doff) + bytes(4) + sfat + b'SFNT' + struct.pack('<HH', 8, 0) + names
    return d + bytes(doff - len(d)) + data

if __name__ == '__main__':
    unittest.main()
