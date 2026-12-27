package dev.nxnative.android;

import java.io.File;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

/** SafeMode and SafeLaunch on the JVM, driven by dm/tools/tests/test_android_safelaunch.py: no arguments; prints "ok" or the failures, one a line */
public final class SafeLaunchJvmTest {
    static int bad;
    static void check(boolean c, String what) { if (!c) { bad++; System.out.println("FAIL " + what); } }

    public static void main(String[] a) throws Exception {
        Method counter = SafeMode.class.getDeclaredMethod("counter", File.class, String.class);
        counter.setAccessible(true);
        File dir = Files.createTempDirectory("safelaunch").toFile();
        File f = (File) counter.invoke(null, dir, "0100000000010000");
        check(f != null && f.getPath().endsWith(File.separator + "safe-mode" + File.separator + "0100000000010000"), "counter names files/safe-mode/<id>");
        check(counter.invoke(null, dir, "not-an-id") == null, "an id no file could be named for gets no counter");
        check(counter.invoke(null, null, "0100000000010000") == null, "no folder, no counter");
        check(counter.invoke(null, dir, null) == null, "no id, no counter");

        check(SafeMode.read(f) == null, "no file yet, no count");
        check(SafeMode.die(f, false) == null, "one death is not the offer");
        check(Integer.valueOf(1).equals(SafeMode.read(f)), "one death counts 1");
        check(SafeMode.die(f, false) == null, "two deaths are not the offer");
        check(Integer.valueOf(3).equals(SafeMode.die(f, false)), "the third death in a row is the offer");
        check(Integer.valueOf(3).equals(SafeMode.read(f)), "the count stands at 3");
        SafeMode.clear(f);
        check(SafeMode.read(f) == null, "clear takes the count away");
        check(SafeMode.die(f, true) == null, "a death of a start that ran starts over at 1");
        check(Integer.valueOf(1).equals(SafeMode.read(f)), "the count is 1 after a played death");

        Files.write(f.toPath(), "not a number".getBytes(StandardCharsets.UTF_8));
        check(SafeMode.read(f) == null, "a file this app cannot read counts as no count");
        check(SafeMode.die(f, false) == null, "a death on a broken file is the first one, not the offer");
        Files.write(f.toPath(), new byte[0]);
        check(SafeMode.read(f) == null, "an empty file counts as no count");

        // ---- The ladder (I13): each death past the limit asks for a plainer start, and the last rung is the plain one I70 had ----
        check(SafeMode.RUNGS == 3, "the ladder has three rungs");
        check(SafeMode.rung(null) == 0, "no count, no rung");
        check(SafeMode.rung(1) == 0 && SafeMode.rung(2) == 0, "below the limit no rung is asked for");
        check(SafeMode.rung(3) == 1, "the third death asks for the first rung");
        check(SafeMode.rung(4) == 2, "the fourth asks for the second");
        check(SafeMode.rung(5) == 3, "the fifth asks for the last rung");
        check(SafeMode.rung(9) == 3, "the ladder does not go past its last rung");
        check(SafeMode.drops(1).contains("frame rate cap") && !SafeMode.drops(1).contains("driver"), "the first rung drops the cap and frame generation, not the driver");
        check(SafeMode.drops(2).contains("driver") && !SafeMode.drops(2).contains("mods"), "the second rung drops the driver, not the mods");
        check(SafeMode.drops(3).contains("mods") && SafeMode.drops(3).contains("driver"), "the last rung drops the mods and the driver");
        check(SafeMode.what(3).startsWith("Run it once with "), "the offer names the rung it would run");
        check(SafeMode.what(3).contains(SafeMode.drops(1)), "the offer says what that rung drops");
        check(!SafeMode.what(2).startsWith("Run it once with "), "below the limit nothing is offered to run");
        check(SafeMode.what(2).contains("starts of this game did not get out"), "below the limit the offer is the sentence it has always been");
        check(SafeMode.what(3, 2).contains(SafeMode.fixedWord(2)), "the offer says which rung last worked");
        check(!SafeMode.what(3, null).contains("The last time"), "with none known the offer says nothing about a rung that worked");
        check(SafeMode.what(3, 0).contains("starts of this game"), "a rung of 0 is not a rung that worked");
        check(SafeMode.fixedWord(1).contains("The last time this game died"), "the sentence says what happened");
        check("safe_step".equals(SafeLaunch.EXTRA_STEP), "the rung rides safe_step");
        check(SafeLaunch.ladderMessage("Celeste", 1).contains("Celeste"), "the ladder's question names the game");
        check(SafeLaunch.ladderMessage("Celeste", 1).contains("Nothing is changed"), "the ladder's question says nothing is changed");
        check(SafeLaunch.ladderMessage("Celeste", 1).contains(SafeMode.drops(1)), "the ladder's question says what the rung drops");

        // ---- The ladder's own records: next to the counter, and a file that cannot be read is no record ----
        String id = "0100000000010000";
        File rf = SafeMode.rungFile(dir, id);
        check(rf != null && rf.getPath().endsWith(".rung"), "the rung has its own file");
        check(SafeMode.rungFile(dir, "not-an-id") == null && SafeMode.fixedFile(dir, "not-an-id") == null, "an id no file could be named for gets no record");
        check(SafeMode.rungFile(null, id) == null, "no folder, no rung file");
        check(SafeMode.readRung(dir, id) == null, "no rung recorded yet");
        SafeMode.noteRung(dir, id, 2);
        check(Integer.valueOf(2).equals(SafeMode.readRung(dir, id)), "the rung is read back");
        check(Integer.valueOf(2).equals(SafeMode.takeRung(dir, id)), "takeRung gives the rung");
        check(SafeMode.readRung(dir, id) == null, "takeRung takes it away");
        Files.write(SafeMode.rungFile(dir, id).toPath(), "broken".getBytes(StandardCharsets.UTF_8));
        check(SafeMode.readRung(dir, id) == null, "a rung file this app cannot read is no rung");
        check(SafeMode.readFixed(dir, id) == null, "no rung worked yet");
        SafeMode.noteFixed(dir, id, 1);
        check(Integer.valueOf(1).equals(SafeMode.readFixed(dir, id)), "the rung that worked is read back");
        SafeMode.noteRung(null, id, 1);
        SafeMode.noteFixed(null, id, 1);
        check(SafeMode.readFixed(dir, id) != null, "a record with no folder changes nothing that is already there");

        check("safe".equals(SafeLaunch.EXTRA), "the intent extra is safe");
        check(SafeLaunch.ASK_MESSAGE.contains("plain settings"), "the question names the plain settings");
        check(SafeLaunch.ASK_MESSAGE.contains("Nothing is changed"), "the question says nothing is changed");
        check(SafeLaunch.ASK_MESSAGE.contains("crash loop"), "the question says why (a crash loop)");
        check("Run safe".equals(SafeLaunch.ASK_YES), "the yes button");
        check("Cancel".equals(SafeLaunch.ASK_NO), "the no button");
        check(SafeLaunch.diedTooMany("Celeste").contains("Celeste"), "the sentence names the game");
        check(SafeLaunch.diedTooMany("Celeste").contains("safe mode"), "the sentence says safe mode");

        System.out.println(bad == 0 ? "ok" : bad + " failed");
        if (bad != 0) System.exit(1);
    }
}