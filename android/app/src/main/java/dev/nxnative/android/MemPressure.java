package dev.nxnative.android;

import android.app.ActivityManager;
import android.content.Context;

import java.util.Locale;

/**
 * PEANUTS (I56): the phone's memory pressure before a game starts, and the one line of warning it earns. A phone
 * running a game with little RAM free is a phone whose game stutters and whose Android kills things: when the free
 * RAM is under an eighth of the total, or Android itself reports low memory (the flag its trim callbacks come with),
 * the game's log gets a "[mem] …" line naming both numbers and saying to close background apps — the log, where a
 * report reads it; nothing blocks a start, and a device that reports no numbers gets no warning rather than a wrong
 * one.
 *
 * Pure apart from the two Android types the check reads (ActivityManager's MemoryInfo), so MemPressureJvmTest runs
 * the numbers on a JVM against stubs (dm/tools/tests/test_android_mempressure.py is the driver).
 */
final class MemPressure {
    private MemPressure() {}

    static final long GB = 1073741824L;

    /** The warning for the phone now, null when there is nothing to say (no numbers, room enough) */
    static String check(Context c) {
        if (c == null) return null;
        ActivityManager am = (ActivityManager) c.getSystemService(Context.ACTIVITY_SERVICE);
        if (am == null) return null;
        ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
        am.getMemoryInfo(mi);
        return note(mi.totalMem, mi.availMem, mi.lowMemory);
    }

    /** The warning for these numbers: null with no numbers to speak of (0) or room enough — at least an eighth free
     *  (the bound is "under", not "at most") and no low-memory flag; otherwise a line naming both numbers, whether
     *  Android said low memory, and what to do */
    static String note(long total, long avail, boolean low) {
        if (total <= 0 || avail <= 0) return null;   // a device that reports 0: no warning rather than a wrong one
        if (!low && avail * 8 >= total) return null;   // room enough
        return "[mem] " + gb(avail) + " GB free of " + gb(total) + " GB"
                + (low ? " — Android reports low memory" : " — the phone is running low")
                + "; close background apps to give the game room.";
    }

    private static String gb(long bytes) {
        return String.format(Locale.ROOT, "%.1f", bytes / (double) GB);
    }
}