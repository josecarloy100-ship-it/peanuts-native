// PEANUTS: new file (ready-made setting packages: TuningProfiles.bundle, the Presets row of Game settings › Performance › Speed)
package dev.nxnative.android;

import java.util.Map;

/** TuningProfiles.bundle for the four presets on the JVM: what each pick writes, the keys a game's profile gates, the caps its lists offer. args: none. Prints "ok" or throws */
public final class TuningProfilesJvmTest {
    private static void check(boolean c, String what) { if (!c) throw new AssertionError(what); }

    /** A profile line as build.gradle writes it: columns 14 (drs), 15 (fps_limit), 16 (dlss_standin), 18 (fps_steps), 19 (vegetation) */
    static Profile line(String drs, String dlss, String steps, String veg, String fpsLimit) {
        String[] c = new String[43];
        java.util.Arrays.fill(c, "");
        c[0] = "01006F8002326000"; c[1] = "Test Game"; c[2] = "0"; c[3] = "x"; c[4] = "v2228224 main=ff1d1c05670db6021c85b624a710b963";
        c[14] = drs; c[15] = fpsLimit; c[16] = dlss; c[18] = steps; c[19] = veg;
        return Profile.parse(String.join("\t", c)).get(0);
    }

    public static void main(String[] args) {
        // The four picks, in the order the list shows them
        check(TuningProfiles.NAMES.length == 4 && TuningProfiles.DETAILS.length == 4, "four presets");
        check("Performance".equals(TuningProfiles.NAMES[0]) && "Maximum performance".equals(TuningProfiles.NAMES[1])
                && "Balanced".equals(TuningProfiles.NAMES[2]) && "Maximum quality".equals(TuningProfiles.NAMES[3]),
                "the order: Performance, Maximum performance, Balanced, Maximum quality");
        String[] labels = TuningProfiles.menuLabels();
        check(labels.length == 4 && labels[0].startsWith("Performance (") && labels[3].contains(TuningProfiles.DETAILS[3]), "each item carries its description");

        int[] limited = {FrameRateCaps.GAME_OWNED, 0, 45, 40, 30, 20};   // a limited game's frame limit list (stored values)
        int[] target = {0, 60, 30, 20, 15};                               // the fps_target list's
        Profile paced = line("1", "0", "1", "1", "30");                   // DRS, whole steps, vegetation, a frame limit (the frame limit list)
        Profile plain = line("1", "0", "1", "1", "");                     // the same without the limit (the fps_target list)
        Profile standin = line("1", "1", "0", "1", "");                   // the DLSS stand-in's game
        Profile bare = line("0", "0", "0", "0", "");                      // no gated rows at all

        // Performance: 60 fps (the stored 0 on the frame limit list, 60 on the fps_target list), DRS 40 %, SGSR 1 with its default sharpening, Hold 60 left as it is, vegetation off
        Map<String, Object> b = TuningProfiles.bundle(0, paced, limited, false);
        check(Integer.valueOf(0).equals(b.get("fps_cap")), "Performance: 60 fps as the stored 0: " + b);
        check(Integer.valueOf(TuningProfiles.DRS_40).equals(b.get("drs2")), "Performance: DRS 40 %");
        check(Integer.valueOf(4).equals(b.get("ndsr_choice2")) && Integer.valueOf(3).equals(b.get("ndsr_sharp")), "Performance: SGSR 1 at the default sharpening");
        check(!b.containsKey("hold60") && Boolean.FALSE.equals(b.get("full_vegetation")), "Performance: Hold 60 untouched, vegetation off: " + b);
        b = TuningProfiles.bundle(0, plain, target, false);
        check(Integer.valueOf(60).equals(b.get("fps_cap")) && Integer.valueOf(TuningProfiles.DRS_40).equals(b.get("drs2")), "Performance on the fps_target list: 60: " + b);
        b = TuningProfiles.bundle(0, bare, target, false);
        check(Integer.valueOf(60).equals(b.get("fps_cap")) && !b.containsKey("hold60") && !b.containsKey("full_vegetation") && !b.containsKey("drs2"),
                "a game with no gated rows: the cap alone: " + b);

        // Maximum performance: the limiter off (Game owned), DRS 30 %, bilinear with the sharpening off
        b = TuningProfiles.bundle(1, paced, limited, false);
        check(Integer.valueOf(FrameRateCaps.GAME_OWNED).equals(b.get("fps_cap")), "Maximum performance: Game owned on the frame limit list");
        check(Integer.valueOf(6).equals(b.get("drs2")) && Integer.valueOf(1).equals(b.get("ndsr_choice2")) && Integer.valueOf(0).equals(b.get("ndsr_sharp")),
                "Maximum performance: DRS 30 %, bilinear, sharpening off: " + b);
        check(!b.containsKey("hold60"), "Maximum performance: Hold 60 untouched");
        b = TuningProfiles.bundle(1, bare, target, false);
        check(Integer.valueOf(0).equals(b.get("fps_cap")), "Maximum performance: Game owned (0) on the fps_target list");

        // Balanced and Maximum quality: 60 fps, DRS 50 % and 70 % (never off: the performance this keeps), Hold 60 on, vegetation on
        b = TuningProfiles.bundle(2, paced, limited, false);
        check(Integer.valueOf(0).equals(b.get("fps_cap")) && Integer.valueOf(TuningProfiles.DRS_50).equals(b.get("drs2"))
                && Boolean.TRUE.equals(b.get("hold60")) && Boolean.TRUE.equals(b.get("full_vegetation")), "Balanced: " + b);
        b = TuningProfiles.bundle(3, plain, target, false);
        check(Integer.valueOf(60).equals(b.get("fps_cap")) && Integer.valueOf(TuningProfiles.DRS_70).equals(b.get("drs2"))
                && Boolean.TRUE.equals(b.get("hold60")) && Boolean.TRUE.equals(b.get("full_vegetation")), "Maximum quality: " + b);
        b = TuningProfiles.bundle(3, bare, target, false);
        check(Integer.valueOf(60).equals(b.get("fps_cap")) && !b.containsKey("drs2") && !b.containsKey("hold60") && !b.containsKey("full_vegetation"),
                "Maximum quality on a bare game: the cap alone: " + b);

        // The DLSS stand-in's game: the stand-in's mode and its sharpness, no ndsr keys; bilinear shows no slider
        b = TuningProfiles.bundle(3, standin, target, false);
        check(Integer.valueOf(0).equals(b.get("dlss_mode")) && Integer.valueOf(3).equals(b.get("dlss_sharp"))
                && !b.containsKey("ndsr_choice2") && !b.containsKey("ndsr_sharp"), "Maximum quality on the stand-in: GSR 2 at the default sharpness: " + b);
        b = TuningProfiles.bundle(1, standin, target, false);
        check(Integer.valueOf(2).equals(b.get("dlss_mode")) && !b.containsKey("dlss_sharp"), "Maximum performance on the stand-in: bilinear, no slider: " + b);

        // A Resolution presets game (simple): the Upscaler and Dynamic resolution rows stay as stored
        b = TuningProfiles.bundle(0, plain, target, true);
        check(!b.containsKey("drs2") && !b.containsKey("ndsr_choice2") && !b.containsKey("dlss_mode"), "a simple game: no DRS or upscaler keys: " + b);
        check(Integer.valueOf(60).equals(b.get("fps_cap")) && Boolean.FALSE.equals(b.get("full_vegetation")), "a simple game keeps its cap and vegetation: " + b);

        // A cap the game's list does not offer is left alone
        check(!TuningProfiles.bundle(0, paced, new int[] {45, 40, 30, 20}, false).containsKey("fps_cap"), "no 60 on the list: no cap written");
        check(!TuningProfiles.bundle(1, paced, new int[] {45, 30}, false).containsKey("fps_cap"), "neither Game owned nor 60: no cap written");
        check(Integer.valueOf(0).equals(TuningProfiles.bundle(1, paced, new int[] {0, 30, 20}, false).get("fps_cap")), "Game owned missing: the stored 0 (60 fps) instead");

        // A game with no profile: the cap and the present's modes, none of the gated keys
        b = TuningProfiles.bundle(0, null, target, false);
        check(Integer.valueOf(60).equals(b.get("fps_cap")) && Integer.valueOf(4).equals(b.get("ndsr_choice2"))
                && !b.containsKey("drs2") && !b.containsKey("hold60") && !b.containsKey("full_vegetation"), "a null profile: " + b);

        // Out of range: nothing
        check(TuningProfiles.bundle(4, paced, limited, false).isEmpty() && TuningProfiles.bundle(-1, paced, limited, false).isEmpty(), "an out-of-range preset writes nothing");

        System.out.println("ok");
    }
}