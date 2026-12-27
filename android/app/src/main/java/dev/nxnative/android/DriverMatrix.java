package dev.nxnative.android;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * PEANUTS: the driver matrix (I36, android/README.md "The driver matrix"). The launcher keeps, per game
 * ({@code files/driver-matrix/<title ID>}), the driver every start used and how each run went: a stop, or a start
 * that ran a minute or more (Safe mode's rule), counts a run for its driver; an end in its first moments counts an
 * early death. The game's driver page says the best ("Best here: Turnip 27.0.0-R2 (2 runs)"): the fewest early
 * deaths, a tie to the more runs, then to the name. The record is only a note — the game's settings still decide
 * the driver, and no state ever stops a run.
 *
 * One text file per game: {@code last=<driver>} (the driver the newest start used) then one
 * {@code run=<driver> <runs> <deaths>} line per driver seen so far, so a driver build's name (its label, which is
 * what tells the installed builds apart) may hold spaces. GameActivity notes the start ({@link #launch}), ExitWatch
 * the end ({@link #note}). A damaged file reads as what is readable; an end with no start of its own records
 * nothing. Pure Java on purpose: {@code DriverMatrixJvmTest} (driven by
 * {@code dm/tools/tests/test_android_driver_matrix.py}) runs the whole of it on a JVM.
 */
final class DriverMatrix {
    private DriverMatrix() {}

    /** The system driver, recorded like any other (the word GpuDriver's own lines use) */
    static final String SYSTEM = "system";

    /** A title ID: sixteen hex digits, the only id a record file here is named for */
    private static final Pattern ID = Pattern.compile("[0-9a-fA-F]{16}");

    /** The game's record file; null with no folder or an id no file could be named for */
    static File file(File dir, String id) {
        if (dir == null || id == null || !ID.matcher(id).matches()) return null;
        return new File(new File(dir, "driver-matrix"), id);
    }

    /** What a record says: the driver the newest start used, and per driver its runs and early deaths */
    static final class Records {
        String last;
        final Map<String, int[]> runs = new LinkedHashMap<>();
    }

    /** The record read; a file this app cannot read reads as empty, and a line it cannot parse is skipped (the rest stands) */
    static Records read(File f) {
        Records r = new Records();
        if (f == null || !f.isFile()) return r;
        try {
            for (String l : new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8).split("\n")) {
                if (l.startsWith("last=")) r.last = l.substring(5).trim();
                else if (l.startsWith("run=")) {
                    String body = l.substring(4).trim();
                    int sp2 = body.lastIndexOf(' ');   // the deaths, then the runs: the driver's name may hold spaces
                    int sp1 = sp2 < 0 ? -1 : body.lastIndexOf(' ', sp2 - 1);
                    if (sp1 > 0 && sp2 > sp1) {
                        try {
                            r.runs.put(body.substring(0, sp1), new int[] {Integer.parseInt(body.substring(sp1 + 1, sp2)), Integer.parseInt(body.substring(sp2 + 1))});
                        } catch (NumberFormatException ignored) {
                            /* a run line without its two numbers is not a run */
                        }
                    }
                }
            }
        } catch (IOException e) {
            /* unreadable: empty */
        }
        return r;
    }

    private static void write(File f, Records r) {
        if (f == null) return;
        StringBuilder s = new StringBuilder();
        if (r.last != null && !r.last.isEmpty()) s.append("last=").append(r.last).append('\n');
        for (Map.Entry<String, int[]> e : r.runs.entrySet())
            s.append("run=").append(e.getKey()).append(' ').append(e.getValue()[0]).append(' ').append(e.getValue()[1]).append('\n');
        try {
            File d = f.getParentFile();
            if (d != null) d.mkdirs();
            Files.write(f.toPath(), s.toString().getBytes(StandardCharsets.UTF_8));
        } catch (IOException ignored) {
            /* no record: no Best here */
        }
    }

    /** A start begins: the driver it runs with becomes the record's last (an end with no start of its own records nothing) */
    static void launch(File dir, String id, String driver) {
        File f = file(dir, id);
        if (f == null || driver == null || driver.isEmpty()) return;
        Records r = read(f);
        r.last = driver;
        write(f, r);
    }

    /** A run ended: a stop or a start that ran a minute or more (played) counts a run for the driver the start used;
     *  an end in its first moments counts an early death as well */
    static void note(File dir, String id, boolean played) {
        File f = file(dir, id);
        if (f == null) return;
        Records r = read(f);
        if (r.last == null || r.last.isEmpty()) return;   // no start of its own: nothing to count
        int[] n = r.runs.computeIfAbsent(r.last, k -> new int[2]);
        n[0]++;
        if (!played) n[1]++;
        write(f, r);
    }

    /** How a driver went for this game, in the page's words; a driver with nothing recorded says nothing */
    static String counts(Records r, String driver) {
        if (r == null || driver == null) return "";
        int[] n = r.runs.get(driver);
        if (n == null) return "";
        String s = n[0] + (n[0] == 1 ? " run" : " runs");
        if (n[1] > 0) s += ", " + n[1] + (n[1] == 1 ? " early death" : " early deaths");
        return s;
    }

    /** The best driver for this game: the fewest early deaths, a tie to the more runs, then to the name; "" with nothing recorded */
    static String best(Records r) {
        if (r == null) return "";
        String best = null;
        int[] bn = null;
        for (Map.Entry<String, int[]> e : r.runs.entrySet()) {
            int[] n = e.getValue();
            if (n[0] <= 0) continue;   // a driver with no run says nothing
            if (best == null || n[1] < bn[1]
                    || n[1] == bn[1] && (n[0] > bn[0] || n[0] == bn[0] && e.getKey().compareTo(best) < 0)) {
                best = e.getKey();
                bn = n;
            }
        }
        return best == null ? "" : best;
    }
}