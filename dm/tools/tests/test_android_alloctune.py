"""alloc_tune (N17/I17, PN_OPTS=alloc_tune) compiles for the phone: dm/peanuts/peanuts_opt.c is part of the Android host (android/host/CMakeLists.txt's
HOST_C), and its mallopt knobs named Bionic constants — M_ARENA_MAX, M_PURGE, M_MADV_FREE. The scudo-era Bionic headers (NDK r27+) stopped declaring
M_ARENA_MAX and M_MADV_FREE, which stopped the whole APK build ("use of undeclared identifier"). Each call now compiles only where its constant exists.

Checked here, with the NDK's own clang for aarch64-linux-android: both copies of the file (dm/peanuts/, the one the Android build compiles, and the
identical dm/host/plat/ copy) pass -fsyntax-only, and the host C still passes on this machine's compiler. The NDK's malloc.h is the authority on which
knobs exist: M_PURGE must still be declared (the knob that remains everywhere), and the two files must stay in sync, one compiled and one not."""
from pathlib import Path
import os
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[3]
COPIES = (ROOT / 'dm/peanuts/peanuts_opt.c', ROOT / 'dm/host/plat/peanuts_opt.c')


def ndk_clang():
    """The NDK's host clang, from ANDROID_NDK_HOME/ANDROID_HOME or the usual SDK locations; newest NDK first"""
    roots = []
    if os.environ.get('ANDROID_NDK_HOME'): roots.append(Path(os.environ['ANDROID_NDK_HOME']))
    if os.environ.get('ANDROID_HOME'): roots.append(Path(os.environ['ANDROID_HOME'], 'ndk'))
    roots += [Path('/usr/local/android-sdk/ndk'), Path.home() / 'Library/Android/sdk/ndk', Path.home() / 'android-sdk/ndk']
    for r in roots:
        if r.is_file(): return r
        if not r.is_dir(): continue
        ndks = sorted((p for p in r.iterdir() if (p / 'toolchains/llvm/prebuilt').is_dir()), key=lambda p: [int(x) for x in p.name.split('.') if x.isdigit()] or [0])
        for n in reversed(ndks):
            cl = next(iter(sorted((n / 'toolchains/llvm/prebuilt').glob('*/bin/clang'))), None)
            if cl is not None: return cl
    return None


CLANG = ndk_clang()


@unittest.skipUnless(CLANG, 'needs the Android NDK (ANDROID_NDK_HOME)')
class BionicSyntax(unittest.TestCase):
    def test_both_copies_compile_for_android(self):
        for f in COPIES:
            with self.subTest(f.relative_to(ROOT).as_posix()):
                r = subprocess.run([str(CLANG), '--target=aarch64-linux-android33', '-fsyntax-only',
                                    '-Wall', '-Wno-unused-function', '-I', str(ROOT / 'dm/peanuts'), str(f)],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_purge_is_still_a_bionic_knob(self):
        # the guard structure only makes sense while M_PURGE exists where the code runs: NDK r28's malloc.h declares it
        malloc_h = next(iter(sorted(CLANG.parents[2].glob('*/sysroot/usr/include/malloc.h'))), None)
        self.assertIsNotNone(malloc_h, 'the NDK sysroot has no malloc.h')
        self.assertIn('define M_PURGE', malloc_h.read_text(errors='replace'))

    def test_the_two_copies_are_in_sync(self):
        a, b = (f.read_bytes() for f in COPIES)
        self.assertEqual(a, b, 'dm/peanuts/peanuts_opt.c and dm/host/plat/peanuts_opt.c drifted apart')


class HostSyntax(unittest.TestCase):
    def test_the_host_c_still_compiles_here(self):
        cc = shutil.which('cc') or shutil.which('clang')
        if not cc: self.skipTest('no host C compiler')
        r = subprocess.run([cc, '-std=gnu11', '-fsyntax-only', '-Wall', '-Wno-unused-function',
                            '-I', str(ROOT / 'dm/peanuts'), str(COPIES[0])], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == '__main__':
    unittest.main()