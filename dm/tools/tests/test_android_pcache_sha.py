"""PEANUTS (I69) the pipeline cache with a checksum: the save writes the file's size and hash beside it
(<cache>.sha), and the next run checks the file against them before the driver deserializes it — a cache damaged
by a power loss mid-save or by bit rot (the kind that crashes a driver mid-load) is dropped and the run starts
empty instead. A file without a sidecar (saved before this check) is judged by its header alone, as before.

Wiring test (the C compiles against the stubs in the gcc recipe): the sidecar's write on save (whole or not at
all, the hash the same function on both sides) and the check's drop on open (file removed, started empty, the log
naming both sides' numbers).
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PSO = REPO / 'dm/gfx/vk_android/vka_pso.c'


class PcacheSha(unittest.TestCase):
    def test_the_save_writes_the_sidecar(self):
        src = PSO.read_text(encoding='utf-8')
        self.assertIn('%s.sha', src)
        i = src.index('the file\'s size and hash beside it')
        self.assertIn('pc_write_atomic(hp, ht, htxt', src[i:i + 900])   # whole or not at all, like the cache itself
        self.assertIn('unlink(hp)', src[i:i + 900])   # a sidecar that cannot be written is removed
        self.assertIn('fnv(d, n, 14695981039346656037ull)', src[i:i + 900])   # the hash both sides compute

    def test_the_open_checks_and_drops(self):
        src = PSO.read_text(encoding='utf-8')
        i = src.index('uint64_t got = fnv(data, n, 14695981039346656037ull);')   # the same hash, over the file read
        self.assertIn('if ((size_t)sz != n || got != h)', src[i:i + 200])
        self.assertIn('unlink(g_pc_path); unlink(hp); free(data); data = NULL; n = 0;', src[i:i + 600])   # the damaged file and its sidecar go, the run starts empty
        self.assertIn('is damaged', src[i:i + 600])
        # the check runs before vkCreatePipelineCache ever sees the data
        j = src.index('VkPipelineCacheCreateInfo ci')
        self.assertLess(i, j)

    def test_the_sidecar_is_beside_the_cache(self):
        src = PSO.read_text(encoding='utf-8')
        i = src.index('the sidecar the save wrote')
        self.assertIn('%s.sha', src[i:i + 600])
        self.assertIn('sscanf(hb, "%llu %llx"', src[i:i + 900])   # size and hash, as written


if __name__ == '__main__':
    unittest.main()