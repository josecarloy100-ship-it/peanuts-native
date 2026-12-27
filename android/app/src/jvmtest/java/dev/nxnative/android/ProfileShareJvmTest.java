package dev.nxnative.android;

import java.util.LinkedHashMap;
import java.util.Map;

/** ProfileShare on the JVM, driven by dm/tools/tests/test_android_profile_share.py: no arguments; prints "ok" or the failures, one a line */
public final class ProfileShareJvmTest {
    static int bad;
    static void check(boolean c, String what) { if (!c) { bad++; System.out.println("FAIL " + what); } }

    public static void main(String[] a) {
        Map<String, String> settings = new LinkedHashMap<>();
        settings.put("gpu_driver", "turnip-27-r2");
        settings.put("fps_cap", "60");
        settings.put("hold60", "1");
        settings.put("note_with_equals", "a=b");
        String text = ProfileShare.write("0.1.7", "0100000000010000", "best with turnip", settings);
        check(text.startsWith("# peanuts profile 1\n"), "the head");
        check(text.contains("app=0.1.7\n") && text.contains("game=0100000000010000\n") && text.contains("note=best with turnip\n"), "the header rows");
        check(text.contains("gpu_driver=turnip-27-r2\n") && text.contains("fps_cap=60\n") && text.contains("hold60=1\n"), "the settings, one a line");
        check(text.contains("note_with_equals=a=b\n"), "a value keeps its own =");

        Map<String, String> back = ProfileShare.parse(text, "0.1.7");
        check("0100000000010000".equals(back.get("game")) && "turnip-27-r2".equals(back.get("gpu_driver"))
                && "60".equals(back.get("fps_cap")) && "1".equals(back.get("hold60")) && "best with turnip".equals(back.get("note")),
                "the text reads back");
        check("a=b".equals(back.get("note_with_equals")), "a value with an = reads back whole");

        check(ProfileShare.parse(text, "0.1.8").isEmpty(), "another app version's text is not one");
        check(ProfileShare.parse(text.replace("game=0100000000010000", "game=not-an-id"), "0.1.7").isEmpty(), "a text without a game is not one");
        check(ProfileShare.parse("not a profile", "0.1.7").isEmpty(), "not a profile");
        check(ProfileShare.parse(null, "0.1.7").isEmpty(), "no text, no profile");
        check(ProfileShare.parse("", "0.1.7").isEmpty(), "an empty text, no profile");
        check(ProfileShare.parse("# peanuts profile 1\napp=0.1.7\ngame=0100000000010000\n=5\nnovalue=\n", "0.1.7").size() == 2, "a row without a key or a value is left out");
        check(ProfileShare.parse(ProfileShare.write("0.1.7", "0100000000010000", null, settings), "0.1.7").get("gpu_driver").equals("turnip-27-r2"), "no note, the settings stay");
        check(!ProfileShare.write("0.1.7", "0100000000010000", null, settings).contains("note="), "no note row when there is none");
        Map<String, String> dirty = new LinkedHashMap<>();
        dirty.put("game", "0100000000010000");
        dirty.put("app", "9.9.9");
        dirty.put("", "x");
        dirty.put("ok", "y");
        String written = ProfileShare.write("0.1.7", "0100000000010000", null, dirty);
        check(!written.contains("app=9.9.9") && !written.contains("\n=\n") && written.contains("ok=y"), "a settings map cannot rename the header or carry an empty key");

        System.out.println(bad == 0 ? "ok" : bad + " failed");
        if (bad != 0) System.exit(1);
    }
}