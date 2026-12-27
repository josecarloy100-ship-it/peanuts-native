"""Stress: the phone's split scenario (many archive jobs, hundreds of MB of records) with and without the per-job store.
Each run is its own process and reports its own peak RSS (RUSAGE_SELF); the tables of the store runs must be the plain
run's byte for byte, and the second store run must scan nothing. Not a unittest: run it directly."""
import os, sys, struct, shutil, subprocess, tempfile, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'dm/gfx/tools'))
os.environ['DM_GAME'] = '01007BB017812000'
import shader_split as ss

CHILD = r'''
import os, runpy, resource, sys
script = sys.argv[1]
sys.path.insert(0, os.path.dirname(script)); sys.argv = [script, *sys.argv[2:]]
try: runpy.run_path(script, run_name='__main__')
except SystemExit: pass
print('PEAKRSS %d' % resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, file=sys.stderr, flush=True)
'''

def stage(sph_type, n, size):
    head = ss.GFX_MAGIC + bytes(0x2c) + struct.pack('<I', sph_type) + bytes(0x4c) + bytes.fromhex('0f00000000000000') * 7 + struct.pack('<Q', n)
    code = bytearray(head) + bytes(size - len(head))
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

tmp = Path(tempfile.mkdtemp())

def run(tag, out, extra_env):
    env = dict(os.environ, DM_GAME='01007BB017812000', J='1', DM_SPLIT_SELECTED='0', DM_GAMES_DIR=str(tmp / 'profiles'))
    for k in ('PN_REUSE_DIR', 'DM_SPLIT_RESUME', 'DM_SPLIT_TARGETED', 'DM_SPLIT_FILES', 'DM_SPLIT_DIRECT'): env.pop(k, None)
    env.update(extra_env)
    argv = [str(REPO / 'dm/gfx/tools/shader_split.py'), str(rom), str(main), str(out / 'pkg'),
            *[str(out / t) for t in ('shader_map.tsv', 'shader_facts.tsv', 'shader_pairs.tsv', 'pso_pairs.tsv')]]
    t = time.monotonic()
    r = subprocess.run([sys.executable, '-c', CHILD, *argv], capture_output=True, text=True, env=env)
    peak = next((int(l.split()[1]) for l in r.stderr.splitlines() if l.startswith('PEAKRSS ')), -1)
    assert r.returncode == 0, tag + ':\n' + r.stdout[-3000:] + r.stderr[-3000:]
    print(f'{tag}: {time.monotonic() - t:.1f} s, pico de RSS {peak / 1024:.0f} MB')
    for ln in r.stdout.splitlines():
        if 'job(s) scanned' in ln or 'resuming' in ln: print('   ', ln.strip())
    return out

N, SIZE = 120, 512 * 1024   # 120 jobs × 2 shaders × ~512 KB ≈ 125 MB de records
rom = tmp / 'romfs'
for i in range(N):
    p = rom / f'Shader/s{i:03}.bnsh'; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(bnsh(stage(0x0461, i * 2 + 1, SIZE), stage(0x1462, i * 2 + 2, SIZE)))
for i in range(30):
    p = rom / f'Model/m{i:02}.bin'; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b'no shaders here %d' % i)
main = tmp / 'main'; main.write_bytes(b'NSO0' + bytes(0x3c) + bytes(range(0x10, 0x20)) + bytes(0x100 - 0x50))

try:
    plain = run('sem store (como um PC)', tmp / 'plain', {})
    reuse = tmp / 'reuse'
    store1 = run('com store, 1a vez', tmp / 'a', {'PN_REUSE_DIR': str(reuse), 'DM_SPLIT_RESUME': str(tmp / 'resume')})
    store2 = run('com store, 2a vez (retomado)', tmp / 'b', {'PN_REUSE_DIR': str(reuse), 'DM_SPLIT_RESUME': str(tmp / 'resume')})
    for t2 in ('shader_map.tsv', 'shader_facts.tsv', 'shader_pairs.tsv', 'pso_pairs.tsv'):
        assert (plain / t2).read_bytes() == (store1 / t2).read_bytes(), t2 + ' difere do run sem store'
        assert (store1 / t2).read_bytes() == (store2 / t2).read_bytes(), t2 + ' difere do retomado'
    assert sorted(os.listdir(plain / 'pkg')) == sorted(os.listdir(store1 / 'pkg'))
    for f in os.listdir(plain / 'pkg'):
        assert (plain / 'pkg' / f).read_bytes() == (store1 / 'pkg' / f).read_bytes(), f
    print('tabelas e pkg byte a byte iguais nos tres runs ✓')
    print(f"{sum(1 for _ in open(plain / 'shader_map.tsv')) - 2} shaders no mapa")
finally:
    shutil.rmtree(tmp, ignore_errors=True)