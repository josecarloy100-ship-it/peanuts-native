"""PEANUTS (N30) pack integrity: checksums.tsv (what Prepare wrote, file by file: relpath, sha256, size —
scripts/pack_android.py's write_checksums) against what is really in the pack, so a pack that changed after Prepare
(a truncated copy, a bad write, bit rot) is told by name before the game runs instead of mid-play. A pack from
before checksums has no manifest and is not checked; the verdict is kept across starts (Verdict) — files as they
were by size and time do not hash again; only the code and its keys are hashed (the shader library passes at its
size); a manifest that cannot be trusted (a line leaving the pack, a line without its checksum) is refused.

PackIntegrity on the JVM (javac -Xlint:all -Werror) against stubs (Context, SharedPreferences, a Prefs with an
in-memory store) — PackIntegrityJvmTest (the spec, byte-intact) prints "ok <checks>". The runner
(test_android_packintegrity.py) drives it, and checks the pack step's side: write_checksums writes the manifest,
refresh_manifest follows an in-place update, and the pack step calls both.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
MAIN = APP / 'src/main/java/dev/nxnative/android'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/PackIntegrityJvmTest.java'
PACK = REPO / 'scripts/pack_android.py'

STUB_CONTEXT = '''package android.content;
public abstract class Context {}
'''

STUB_PREFS_API = '''package android.content;
public interface SharedPreferences {
    String getString(String key, String defValue);
    Editor edit();
    interface Editor { Editor putString(String key, String value); boolean commit(); }
}
'''

# A Prefs with an in-memory store (the JvmTest keeps its verdicts across the two starts of one run)
STUB_PREFS = '''package dev.nxnative.android;
import android.content.Context;
import android.content.SharedPreferences;
import java.util.HashMap;
import java.util.Map;
final class Prefs {
    private static final Map<String, Map<String, String>> STORES = new HashMap<>();
    static SharedPreferences open(Context c, String name) {
        return new SharedPreferences() {
            private final Map<String, String> m = STORES.computeIfAbsent(name, k -> new HashMap<>());
            public String getString(String key, String defValue) { String v = m.get(key); return v != null ? v : defValue; }
            public Editor edit() {
                return new Editor() {
                    public Editor putString(String key, String value) { m.put(key, value); return this; }
                    public boolean commit() { return true; }
                };
            }
        };
    }
}
'''


class PackIntegrityJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_manifest_against_the_pack(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            stubs = tmp / 'stubs'
            (stubs / 'android/content').mkdir(parents=True)
            (stubs / 'dev/nxnative/android').mkdir(parents=True)
            (stubs / 'android/content/Context.java').write_text(STUB_CONTEXT, encoding='utf-8')
            (stubs / 'android/content/SharedPreferences.java').write_text(STUB_PREFS_API, encoding='utf-8')
            (stubs / 'dev/nxnative/android/Prefs.java').write_text(STUB_PREFS, encoding='utf-8')
            out = tmp / 'classes'
            out.mkdir()
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out),
                                str(stubs / 'android/content/Context.java'), str(stubs / 'android/content/SharedPreferences.java'),
                                str(stubs / 'dev/nxnative/android/Prefs.java'),
                                str(MAIN / 'Verdict.java'), str(MAIN / 'PackIntegrity.java'), str(TEST)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[:4000])
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.PackIntegrityJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn('FAIL', r.stdout)
            self.assertTrue(r.stdout.strip().startswith('ok '), r.stdout)


class PackIntegrityPackStep(unittest.TestCase):
    def test_the_pack_step_writes_and_refreshes_the_manifest(self):
        src = PACK.read_text(encoding='utf-8')
        self.assertIn("CHECKSUMS = 'checksums.tsv'", src)
        self.assertIn('def write_checksums(out):', src)
        self.assertIn('def refresh_manifest(out):', src)
        self.assertIn('def sha256_file(f):', src)
        # the pack step's last word, and the in-place update's follow-up
        self.assertIn('write_checksums(out)   # PEANUTS (N30)', src)
        self.assertIn('refresh_manifest(out)   # PEANUTS (N30)', src)
        # the manifest's own shape, as the JvmTest's manifest() writes it
        self.assertIn("'# relpath\\tsha256\\tsize\\n'", src)


if __name__ == '__main__':
    unittest.main()