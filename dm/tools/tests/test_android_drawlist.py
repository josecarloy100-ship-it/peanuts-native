"""PEANUTS (I74) the light frame capture: DM_VK_DRAW_LIST=<n> — the first n frames past the warm-up (frame > 10)
list every draw the replay makes as one log line: the frame, the draw's number in it, the shader keys' hashes
(what names the pipeline), the instances and the vertex or index count. The capture an issue report attaches: the
keys say which draws a frame is made of, and nothing of the state goes in, so the line stays small.

Wiring test (the C compiles against the stubs in the gcc recipe): the switch, the warm-up bound, the per-draw line
with the three shader keys, and that it sits beside the shader-stats block (the draws it lists are the ones the
replay makes, after the skips).
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DRAW = REPO / 'dm/gfx/vk_android/vka_draw.c'


class DrawList(unittest.TestCase):
    def test_the_capture(self):
        src = DRAW.read_text(encoding='utf-8')
        self.assertIn('DM_VK_DRAW_LIST', src)
        self.assertIn('VKA_ENV("DM_VK_DRAW_LIST", 0)', src)
        i = src.index('draw list, frame')
        self.assertIn('f > 10 && f <= 10 + (uint64_t)dlc', src[max(0, i - 500):i])   # the first n frames past the warm-up
        self.assertIn('#%llu %016llx %016llx %016llx inst %u %s %d', src[i:i + 400])   # the draw's number, the three keys, instances, count
        self.assertIn('sh[0] ? (unsigned long long)sh[0]->key : 0ull', src[i:i + 700])

    def test_beside_the_shader_stats(self):
        src = DRAW.read_text(encoding='utf-8')
        s = src.index('DM_VK_SHADER_STATS', src.index('DM_VK_DRAW_LIST') - 3000)   # the block the capture sits after
        d = src.index('DM_VK_DRAW_LIST')
        self.assertLess(s, d)
        # after the skips: the draws it lists are the ones the replay makes
        k = src.index('skip_fs(sh[1]->key)')
        self.assertLess(k, d)

    def test_the_catalog_has_it(self):
        tsv = (REPO / 'docs/env_switches.tsv').read_text(encoding='utf-8')
        row = next((l for l in tsv.split('\n') if l.startswith('DM_VK_DRAW_LIST\t')), None)
        self.assertIsNotNone(row, 'DM_VK_DRAW_LIST is not in the catalog')
        f = row.split('\t')
        self.assertEqual(f[1], 'diagnostic')
        self.assertTrue(len(f) > 2 and f[2].strip(), 'DM_VK_DRAW_LIST has no meaning')
        adv = (REPO / 'docs/advanced_settings.tsv').read_text(encoding='utf-8')
        self.assertIn('DM_VK_DRAW_LIST\t', adv)


if __name__ == '__main__':
    unittest.main()