package dev.nxnative.android;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

/** DriverMatrix on the JVM, driven by dm/tools/tests/test_android_driver_matrix.py: no arguments; prints "ok" or the failures, one a line */
public final class DriverMatrixJvmTest {
    static int bad;
    static void check(boolean c, String what) { if (!c) { bad++; System.out.println("FAIL " + what); } }

    public static void main(String[] a) throws Exception {
        File dir = Files.createTempDirectory("driver-matrix").toFile();
        File f = DriverMatrix.file(dir, "0100000000010000");
        check(f != null && f.getPath().endsWith(File.separator + "driver-matrix" + File.separator + "0100000000010000"), "file names files/driver-matrix/<id>");
        check(DriverMatrix.file(dir, "not-an-id") == null, "an id no file could be named for gets no file");
        check(DriverMatrix.file(null, "0100000000010000") == null, "no folder, no file");

        // a launch records the driver the start used; an end notes a run against it
        DriverMatrix.launch(dir, "0100000000010000", "turnip-27-r2");
        DriverMatrix.note(dir, "0100000000010000", true);
        DriverMatrix.Records r = DriverMatrix.read(f);
        check("turnip-27-r2".equals(r.last), "the last start's driver is the record's last");
        check(r.runs.size() == 1 && r.runs.get("turnip-27-r2")[0] == 1 && r.runs.get("turnip-27-r2")[1] == 0, "a normal stop is one run, no early death");
        check(DriverMatrix.counts(r, "turnip-27-r2").equals("1 run"), "the counts of one clean run");
        check("turnip-27-r2".equals(DriverMatrix.best(r)), "the driver with the record is the best");

        // an early end of a start that ran under a minute counts a death; two runs, one death
        DriverMatrix.launch(dir, "0100000000010000", "turnip-27-r3");
        DriverMatrix.note(dir, "0100000000010000", false);
        DriverMatrix.note(dir, "0100000000010000", true);
        r = DriverMatrix.read(f);
        check("turnip-27-r3".equals(r.last), "a later start replaces the last");
        check(r.runs.get("turnip-27-r3")[1] == 1, "an end in the first moments is an early death");
        check(DriverMatrix.counts(r, "turnip-27-r3").equals("2 runs, 1 early death"), "the counts with a death");

        // best: fewer early deaths wins, a tie the more runs, then the name
        check("turnip-27-r2".equals(DriverMatrix.best(r)), "the driver with no deaths beats one with a death");
        DriverMatrix.note(dir, "0100000000010000", true);   // r2 now: 2 runs, 0 deaths
        r = DriverMatrix.read(f);
        check("turnip-27-r2".equals(DriverMatrix.best(r)), "the tie of two runs goes to the more runs");
        DriverMatrix.note(dir, "0100000000010000", true);   // r3 now: 3 runs, 1 death
        r = DriverMatrix.read(f);
        check("turnip-27-r2".equals(DriverMatrix.best(r)), "0 deaths still beats 1 death");

        // a driver with nothing recorded says nothing
        check("".equals(DriverMatrix.counts(r, "system")), "no record, no counts");
        check("".equals(DriverMatrix.counts(new DriverMatrix.Records(), "system")), "an empty record says nothing");

        // no start of its own records nothing
        File orphan = DriverMatrix.file(dir, "0100000000020000");
        DriverMatrix.note(dir, "0100000000020000", true);
        check(DriverMatrix.read(orphan).runs.isEmpty(), "an end with no start records nothing");

        // the system driver records like any other
        DriverMatrix.launch(dir, "0100000000030000", DriverMatrix.SYSTEM);
        DriverMatrix.note(dir, "0100000000030000", false);
        r = DriverMatrix.read(DriverMatrix.file(dir, "0100000000030000"));
        check("1 run, 1 early death".equals(DriverMatrix.counts(r, DriverMatrix.SYSTEM)), "the system driver is recorded too");

        // a damaged file reads as empty, a start is never stopped by state
        File broken = DriverMatrix.file(dir, "0100000000040000");
        check(broken != null, "file exists for the broken write");
        Files.write(broken.toPath(), "last=turnip-9\nrun=x 3\nnot a line\n".getBytes(StandardCharsets.UTF_8));
        r = DriverMatrix.read(broken);
        check("turnip-9".equals(r.last), "a readable line is kept");
        check(r.runs.isEmpty(), "a run line without its two numbers is not");

        System.out.println(bad == 0 ? "ok" : bad + " failed");
        if (bad != 0) System.exit(1);
    }
}