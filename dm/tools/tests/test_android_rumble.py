"""PEANUTS (I79) Rumble HD: the game's rumble through VibrationEffect.Composition's primitives — a quick rise to
the game's level and a quick fall, one tick long — when the vibrator supports them, and the amplitude one-shot as
the fallback below that (an API-31 vibrator, or one without the primitives). The tick's composition (Rumble.tick)
lands Bananza's short, sharp peaks as crisp taps instead of the motor's slow spin-up; the 2 s one-shot stays for
the rest.

Wiring test (the source contract, like the other Rumble checks): the Composition path with its primitives and the
level scaling, the one-shot fallback, the per-vibrator query remembered once, and the tick-length composition.
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
RUMBLE = REPO / 'android/app/src/main/java/dev/nxnative/android/Rumble.java'


class RumbleHd(unittest.TestCase):
    def setUp(self):
        self.src = RUMBLE.read_text(encoding='utf-8')

    def test_the_hd_path(self):
        self.assertIn('PEANUTS (I79)', self.src)
        self.assertIn('PRIMITIVE_QUICK_RISE', self.src)
        self.assertIn('PRIMITIVE_QUICK_FALL', self.src)
        self.assertIn('startComposition()', self.src)
        self.assertIn('.compose()', self.src)

    def test_the_fallback_stays(self):
        self.assertIn('VibrationEffect.createOneShot(2_000, m.getValue())', self.src)   # the one-shot below the primitives
        self.assertIn('api31()', self.src)   # the Composition classes need API 31

    def test_the_query_is_remembered(self):
        self.assertIn('areAllPrimitivesSupported', self.src)
        self.assertIn('Map<Vibrator, Boolean> comp', self.src)   # per vibrator, asked once
        self.assertIn('compOk(', self.src)

    def test_the_tick_length(self):
        self.assertIn('COMP_DUR_MS = 40', self.src)   # the composition is as long as the envelope's tick


if __name__ == '__main__':
    unittest.main()