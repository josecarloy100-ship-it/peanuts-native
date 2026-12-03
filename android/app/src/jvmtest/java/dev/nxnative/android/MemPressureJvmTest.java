package dev.nxnative.android;

/**
 * PEANUTS (I56) on the JVM: MemPressure.note's numbers, run by dm/tools/tests/test_android_mempressure.py with stubs for Context and ActivityManager
 * (check() on the stub answers null, since a stubbed system reports no memory). Printed lines start with "ok ".
 */
public final class MemPressureJvmTest {
    static final long GB = 1073741824L;

    private MemPressureJvmTest() {}

    public static void main(String[] args) {
        // 1. A phone with plenty of RAM free and no low-memory flag: no warning
        expect("plenty of RAM", null, MemPressure.note(8 * GB, 5 * GB, false));
        // 2. Android reports low memory: a warning, with both numbers, the flag, and what to do
        String n = MemPressure.note(8 * GB, 1 * GB, true);
        expect("low memory flag warns", true, n != null && n.startsWith("[mem] ") && n.contains("1.0 GB free of 8.0 GB")
                && n.contains("low memory") && n.contains("close background apps"));
        // 3. Little RAM free and no flag: still a warning (under an eighth of the RAM free)
        expect("under an eighth free warns", true, MemPressure.note(8 * GB, 900L * 1024 * 1024, false) != null);
        // 4. Exactly an eighth free, no flag: room enough, no warning (the bound is "under an eighth", not "at most")
        expect("an eighth free is enough", null, MemPressure.note(8 * GB, GB, false));
        // 5. No numbers (a device that reports 0): no warning rather than a wrong one
        expect("no numbers", null, MemPressure.note(0, 0, false));
        expect("avail only", null, MemPressure.note(0, 5 * GB, false));
        // 6. check() without a real system: null, never a crash
        expect("check without a system", null, MemPressure.check(null));
        System.out.println("ok " + 6 + " checks");
    }

    static void expect(String what, Object want, Object got) {
        if (want == null ? got != null : !want.equals(got)) {
            System.out.println("FAIL " + what + ": want " + want + ", got " + got);
            System.exit(1);
        }
        System.out.println("ok " + what);
    }
}