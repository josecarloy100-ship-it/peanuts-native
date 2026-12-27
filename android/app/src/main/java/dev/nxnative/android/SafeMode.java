package dev.nxnative.android;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.regex.Pattern;

/**
 * PEANUTS: safe mode (I70) and its ladder (I13), the crash loop's way out (android/README.md "When the game stops unexpectedly").
 *
 * A run that reached the host and died counts, per title, in {@code files/safe-mode/<title ID>}: one death is not the offer, the third
 * in a row is. A run that reached a minute was a game played and starts the count over, so a phone that plays for an hour and crashes
 * once is not asked about safe mode. The ladder (I13) escalates with the count: the third death asks for the first rung (the frame rate
 * cap off, the game's own frame rate), the fourth for the second (+ the system's own driver), the fifth and beyond for the last rung
 * (+ the game's own pack, never a build with mods, and none of the player's lines) — the plain start I70 had. Each rung is named in the
 * offer ({@link #what}), and the rung a start last ran at ({@code <title ID>.rung}, noted when the start begins) and the rung that last
 * worked ({@code <title ID>.fixed}, noted when that start ran a minute or more) ride the next offer's sentences, so a game that keeps
 * dying says what already proved itself.
 *
 * Pure Java on purpose: the records are the app's own files, and {@code SafeLaunchJvmTest} (driven by
 * {@code dm/tools/tests/test_android_safelaunch.py}) runs the whole of it on a JVM, without a phone. A record this app cannot read is
 * no record: nothing here throws at a player.
 */
final class SafeMode {
    private SafeMode() {}

    /** The ladder's rungs (I13): 1 the cap off, 2 + the system driver, 3 + nothing of the player's (the plain start I70 had) */
    static final int RUNGS = 3;

    /** A title ID: sixteen hex digits, the only id a record file here is named for (anything else gets no counter and no rung records) */
    private static final Pattern ID = Pattern.compile("[0-9a-fA-F]{16}");

    /** The counter's file for a title, {@code <app files>/safe-mode/<title ID>}; null with no folder or an id no file could be named for */
    static File counter(File dir, String id) {
        return record(dir, id, null);
    }

    /** The rung a start last ran at, {@code <app files>/safe-mode/<title ID>.rung}; null as {@link #counter} */
    static File rungFile(File dir, String id) {
        return record(dir, id, ".rung");
    }

    /** The rung that last worked, {@code <app files>/safe-mode/<title ID>.fixed}; null as {@link #counter} */
    static File fixedFile(File dir, String id) {
        return record(dir, id, ".fixed");
    }

    private static File record(File dir, String id, String suffix) {
        if (dir == null || id == null || !ID.matcher(id).matches()) return null;
        return new File(new File(dir, "safe-mode"), id + (suffix == null ? "" : suffix));
    }

    /** The count in a record file, null when there is none or the file is not a number this app can read (empty, broken, gone) */
    static Integer read(File f) {
        if (f == null || !f.isFile()) return null;
        try {
            String s = new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8).trim();
            return s.isEmpty() ? null : Integer.valueOf(s);
        } catch (IOException | NumberFormatException e) {
            return null;   // a file this app cannot read counts as no count
        }
    }

    private static void write(File f, int n) {
        try {
            File d = f.getParentFile();
            if (d != null) d.mkdirs();
            Files.write(f.toPath(), Integer.toString(n).getBytes(StandardCharsets.UTF_8));
        } catch (IOException e) {
            /* no record: the offer just does not come */
        }
    }

    /** The count after one more end of a run: {@code played} (a minute or more in) starts over at 1. Returns the count when the offer
     *  comes (three in a row), null below it; the file stands at the count either way */
    static Integer die(File f, boolean played) {
        if (f == null) return null;
        Integer was = read(f);
        int n = played || was == null ? 1 : was + 1;
        write(f, n);
        return n >= 3 ? Integer.valueOf(n) : null;
    }

    /** The count away (a start that ran as it usually does leaves nothing of the offer behind) */
    static void clear(File f) {
        if (f != null && f.isFile() && !f.delete()) f.deleteOnExit();
    }

    /** The rung a count asks for: none below the limit, then one rung per death past it, the last rung for good (I13) */
    static int rung(Integer count) {
        if (count == null) return 0;
        return Math.min(RUNGS, Math.max(0, count - 2));
    }

    /** What a rung drops, in the offer's words (the test pins the words each rung may and may not name) */
    static String drops(int r) {
        switch (r) {
            case 1: return "the frame rate cap off, so the game runs at its own frame rate";
            case 2: return "the frame rate cap and the graphics driver off, so the system's own driver runs the game";
            case 3: return "the frame rate cap, the graphics driver and the mods off, so the game runs from its own pack as the app's defaults have it";
            default: return "";
        }
    }

    /** The sentence that says what happened when a rung worked last (the offer's tail, I13) */
    static String fixedWord(int rung) {
        return "The last time this game died, running it at rung " + rung + " worked.";
    }

    /** What the notice says of a count: below the limit, the sentence it has always been; at it, the offer that names the rung it
     *  would run and, when one is known, the rung that worked last */
    static String what(int count) {
        return what(count, null);
    }

    static String what(int count, Integer fixed) {
        String howMany = count + (count == 1 ? " start" : " starts") + " of this game did not get out.";
        int r = rung(count);
        if (r == 0) return howMany;
        StringBuilder s = new StringBuilder("Run it once with " + drops(r) + ". " + howMany
                + " Nothing is changed: the next start is the usual one.");
        if (fixed != null && fixed > 0) s.append(' ').append(fixedWord(fixed));
        return s.toString();
    }

    // ---- The ladder's own records: the rung a start ran at, and the rung that worked ----

    static Integer readRung(File dir, String id) { return read(rungFile(dir, id)); }

    static void noteRung(File dir, String id, int rung) {
        File f = rungFile(dir, id);
        if (f != null) write(f, rung);
    }

    /** The rung a start ran at, and away with it: the record rides one start, from its beginning to its end */
    static Integer takeRung(File dir, String id) {
        Integer r = readRung(dir, id);
        File f = rungFile(dir, id);
        if (f != null && f.isFile()) f.delete();
        return r;
    }

    static Integer readFixed(File dir, String id) { return read(fixedFile(dir, id)); }

    static void noteFixed(File dir, String id, int rung) {
        File f = fixedFile(dir, id);
        if (f != null) write(f, rung);
    }
}