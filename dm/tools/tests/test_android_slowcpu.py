"""PEANUTS (I59) frames limited by the CPU's frequency, marked in the log: a frame that took long (over twice the
period and over 33 ms) with the CPU below its cap was held by the clocks, not the GPU — the pace line's MHz read at
a frame (Forgejo #224, #248, #264's marks), at most one a second, and never for a scene switch (the gap above the
mark's is that instead).

Wiring test (the C compiles against the stubs in the gcc recipe): the cpufreq reader, the mark's thresholds and
rate limit, and that the mark sits beside the scene-state detection (a scene switch takes the mark's place).
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PERF = REPO / 'dm/gfx/vk_android/vka_perf.c'


class SlowCpuMark(unittest.TestCase):
    def test_the_cpu_reader(self):
        src = PERF.read_text(encoding='utf-8')
        self.assertIn('pace_cpu_pct', src)
        i = src.index('static int pace_cpu_pct(void) {')
        self.assertIn('scaling_cur_freq', src[i:i + 800])
        self.assertIn('scaling_max_freq', src[i:i + 900])
        self.assertIn('return any ? low : -1', src[i:i + 1200])   # -1 when nothing is readable: no mark

    def test_the_mark(self):
        src = PERF.read_text(encoding='utf-8')
        self.assertIn('frame held by the clocks', src)
        self.assertIn('now - gap_last > period_ns * 2 && now - gap_last > 33000000ll', src)   # over twice the period and over 33 ms
        self.assertIn('if (now - mark_at > 1000000000ll)', src)   # at most one mark a second
        self.assertIn('if (pct >= 0 && pct < 90)', src)   # …with the CPU below 90 % of its cap

    def test_beside_the_scene_state(self):
        src = PERF.read_text(encoding='utf-8')
        s = src.index('scene switch: the present gap')
        m = src.index('frame held by the clocks')
        self.assertLess(s, m)
        # the mark is the else of the scene-switch branch: a scene switch is not a slow frame
        self.assertIn('else if (gap_last', src[s:m])


if __name__ == '__main__':
    unittest.main()