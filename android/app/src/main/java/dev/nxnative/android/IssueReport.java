package dev.nxnative.android;

import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;
import java.util.Arrays;

/**
 * PEANUTS (I35): the issue report — what a player sends when a game misbehaves. A summary of what is known (the
 * game, the app build, the device, the driver, the game's profile, the frame metrics), the player's own words
 * under "What happened (…)", and a URL to the repository's new-issue form with the template and the encoded
 * fields, so reporting is one tap and the report carries the facts a fix needs.
 *
 * Pure string code: IssueReportJvmTest runs it on a JVM (dm/tools/tests/test_android_issuereport.py is the
 * driver). ASCII only (the report travels through forms and terminals), a null or empty argument drops its line,
 * invalid frame samples are ignored rather than fatal.
 */
final class IssueReport {
    private IssueReport() {}

    /** The summary's lines: every one when all is known, dropped when an argument is null or empty; the game line
     *  stays (a "?" for a game without a name or id), then the prompt for the player's text */
    static String summary(String name, String titleId, String appBuild, String device, String driver, String profile, String metrics) {
        StringBuilder b = new StringBuilder();
        String game = name != null && !name.isEmpty() ? name : titleId != null && !titleId.isEmpty() ? titleId : "?";
        b.append("Game: ").append(game);
        if (titleId != null && !titleId.isEmpty() && name != null && !name.isEmpty()) b.append(" (").append(titleId).append(")");
        b.append('\n');
        line(b, "App build: ", appBuild);
        line(b, "Device: ", device);
        line(b, "Driver: ", driver);
        line(b, "Game profile: ", profile);
        line(b, "Frames: ", metrics);
        b.append("What happened (the game's behaviour, when it started, what you changed):");
        return b.toString();
    }

    private static void line(StringBuilder b, String label, String value) {
        if (value != null && !value.isEmpty()) b.append(label).append(value).append('\n');
    }

    /** The frame-time ring as one line of metrics: the median, the p95 and the 1% low (in frames a second) for a
     *  full ring, the median alone for few frames, null without samples. Invalid samples (NaN, out of order) are
     *  ignored, not fatal */
    static String metrics(float[] ring, int count) {
        if (ring == null || count <= 0) return null;
        float[] v = new float[count];
        int n = 0;
        for (int i = 0; i < count; i++) {
            float x = ring[i];
            if (x == x && x > 0 && x < 10000) v[n++] = x;   // NaN check, and a sane frame time
        }
        if (n == 0) return null;
        float[] s = Arrays.copyOf(v, n);
        Arrays.sort(s);
        String head = "last " + n + " frames: median " + fmt(median(s)) + " ms";
        if (n < 20) return head;   // few frames: the median only, no percentiles
        return head + ", p95 " + fmt(percentile(s, 0.95f)) + " ms, 1% low " + fmt(1000f / percentile(s, 0.99f)) + " fps";
    }

    private static float median(float[] sorted) {
        int n = sorted.length;
        return n % 2 == 1 ? sorted[n / 2] : (sorted[n / 2 - 1] + sorted[n / 2]) / 2f;
    }

    private static float percentile(float[] sorted, double p) {
        if (sorted.length == 0) return 0;
        int i = (int) Math.ceil(p * sorted.length) - 1;
        return sorted[Math.max(0, Math.min(sorted.length - 1, i))];
    }

    private static String fmt(float v) {
        return String.format(java.util.Locale.ROOT, "%.1f", v);
    }

    /** The new-issue URL: the template, the player's words encoded (spaces, newlines, ampersands), the phone's model
     *  when there is one */
    static String url(String repo, String template, String what, String model) {
        StringBuilder b = new StringBuilder("https://github.com/").append(repo).append("/issues/new?template=").append(template)
                .append("&what=").append(enc(what));
        if (model != null && !model.isEmpty()) b.append("&model=").append(enc(model));
        return b.toString();
    }

    private static String enc(String s) {
        try {
            return URLEncoder.encode(s == null ? "" : s, "UTF-8");
        } catch (UnsupportedEncodingException e) {
            return "";   // UTF-8 is always there
        }
    }
}