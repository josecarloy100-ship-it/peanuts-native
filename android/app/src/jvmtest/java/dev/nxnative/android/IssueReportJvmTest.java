package dev.nxnative.android;

/**
 * IssueReport on the JVM, driven by dm/tools/tests/test_android_issuereport.py: the summary's lines (every one when
 * all is known, dropped when an argument is null or empty), the metrics from a frame-time ring (and null without
 * samples), and the new-issue URL's template and encoded fields. Prints "ok" or the failures, one a line.
 */
public final class IssueReportJvmTest {
    static int bad;

    static void check(boolean c, String what) { if (!c) { bad++; System.out.println("FAIL " + what); } }

    public static void main(String[] args) {
        // the summary: every line when all is known
        String s = IssueReport.summary("Test Game", "040074A01BF12000", "0.1.7 (abc1234)", "FakePhone, Android 14 (SDK 34)",
                "Turnip V39", "Test Game", "last 120 frames: median 16.7 ms, p95 20.1 ms, 1% low 45 fps");
        check(s.contains("Game: Test Game (040074A01BF12000)"), "the game line: " + s);
        check(s.contains("App build: 0.1.7 (abc1234)"), "the app line");
        check(s.contains("Device: FakePhone, Android 14 (SDK 34)"), "the device line");
        check(s.contains("Driver: Turnip V39"), "the driver line");
        check(s.contains("Game profile: Test Game"), "the profile line");
        check(s.contains("Frames: last 120 frames"), "the metrics line");
        check(s.contains("What happened ("), "the prompt for the player's text");
        check(s.chars().allMatch(c -> c < 128), "ASCII only");
        // a null or empty argument drops its line; the game line stays
        String t = IssueReport.summary("Test Game", "040074A01BF12000", null, "", "X driver", null, null);
        check(!t.contains("App build") && !t.contains("Device:") && !t.contains("Game profile") && !t.contains("Frames:"), "empty arguments drop their lines: " + t);
        check(t.contains("Driver: X driver") && t.contains("Game: Test Game (040074A01BF12000)"), "the known lines stay");
        check(IssueReport.summary(null, "", null, null, null, null, null).contains("Game: ?"), "a game without a name or id");
        // the metrics from a ring of frame times
        float[] ms = new float[64];
        for (int i = 0; i < ms.length; i++) ms[i] = 16.0f + (i % 8);
        String m = IssueReport.metrics(ms, 64);
        check(m != null && m.startsWith("last 64 frames: median ") && m.contains("p95 ") && m.contains("1% low "), "metrics from a full ring: " + m);
        check(IssueReport.metrics(ms, 0) == null, "no frames read");
        check(IssueReport.metrics(null, 5) == null, "no ring");
        float[] few = new float[5];
        for (int i = 0; i < few.length; i++) few[i] = 16.0f + i;
        String fm = IssueReport.metrics(few, 5);
        check(fm != null && fm.startsWith("last 5 frames: median") && !fm.contains("p95"), "few frames: the median only, no percentiles: " + fm);
        float[] mixed = new float[20];
        for (int i = 0; i < mixed.length; i++) mixed[i] = i < 15 ? 16.0f + i : Float.NaN;
        check(IssueReport.metrics(mixed, 20) != null, "invalid samples are ignored, not fatal");
        // the URL: the template, the encoded free text, the optional model
        String u = IssueReport.url("owner/name", "1_game_problem.yml", "line one\nline two & more", "Fake Phone");
        check(u.startsWith("https://github.com/owner/name/issues/new?template=1_game_problem.yml&what="), "the url's start: " + u);
        check(u.contains("line+one%0Aline+two+%26+more"), "what is encoded (spaces, newline, ampersand): " + u);
        check(u.endsWith("&model=Fake+Phone"), "the model, encoded: " + u);
        check(!IssueReport.url("o/n", "t.yml", "w", "").contains("&model="), "an empty model adds no field");
        check(!IssueReport.url("o/n", "t.yml", "w", null).contains("&model="), "a null model adds no field");
        System.out.println(bad == 0 ? "ok" : bad + " failed");
    }
}