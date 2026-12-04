"""PEANUTS (I44) anisotropy and mip bias as launcher knobs: DM_VK_MAX_ANISO=<n> caps the anisotropy samplers get
on top of the game's own and the device's limit (16x down to 4x saves bandwidth with a small visual loss), and
DM_VK_MIP_BIAS=<b> (in LODs) is added to every sampler's mip LOD bias (positive sharpens, negative softens), both
clamped to the device's own limits. The knobs live where the sampler is made (vka_tex.c sampler_of), read through
the cached VKA_ENV so a live control line changes them at the next sampler.

Wiring test (the C compiles against the stubs in the gcc recipe; no android.jar here): the reads and the clamps,
and the catalog's rows for the two switches.
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TEX = REPO / 'dm/gfx/vk_android/vka_tex.c'


class SamplerKnobs(unittest.TestCase):
    def test_the_aniso_cap(self):
        src = TEX.read_text(encoding='utf-8')
        self.assertIn('VKA_ENV("DM_VK_MAX_ANISO", 0)', src)   # the cached read, in sampler_of
        self.assertIn('if (acap > 0 && aniso > acap) aniso = (float)acap;', src)   # the cap only when set, and only downward

    def test_the_mip_bias(self):
        src = TEX.read_text(encoding='utf-8')
        self.assertIn('VKA_ENVF("DM_VK_MIP_BIAS", 0.0)', src)   # a float switch (LODs are fractional)
        self.assertIn('if (mb != 0.0) { bias = bias + (float)mb;', src)
        self.assertIn('if (bias > bl) bias = bl; if (bias < -bl) bias = -bl; }', src)   # the device's limit still rules

    def test_the_catalog_has_them(self):
        tsv = (REPO / 'docs/env_switches.tsv').read_text(encoding='utf-8')
        for name in ('DM_VK_MAX_ANISO', 'DM_VK_MIP_BIAS'):
            row = next((l for l in tsv.split('\n') if l.startswith(name + '\t')), None)
            self.assertIsNotNone(row, name + ' is not in the catalog')
            f = row.split('\t')
            self.assertEqual(f[1], 'switch', name + ' is a switch, not a diagnostic')
            self.assertTrue(len(f) > 2 and f[2].strip(), name + ' has no meaning')
        adv = (REPO / 'docs/advanced_settings.tsv').read_text(encoding='utf-8')
        for name in ('DM_VK_MAX_ANISO', 'DM_VK_MIP_BIAS'):
            self.assertIn(name + '\t', adv)


if __name__ == '__main__':
    unittest.main()