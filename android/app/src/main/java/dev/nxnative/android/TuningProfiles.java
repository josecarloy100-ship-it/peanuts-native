package dev.nxnative.android;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * PEANUTS (R60): the ready-made setting packages — TuningProfiles.bundle, the Presets row of Game settings ›
 * Performance › Speed. Four picks, one writing a game's settings all at once: Performance (frame rate first: the
 * 60 fps cap, dynamic resolution 40 %, SGSR 1 or the stand-in's GSR 2, vegetation off), Maximum performance (the
 * most frame rate this game can reach: the limiter off, dynamic resolution 30 %, bilinear with the sharpening off,
 * vegetation off), Balanced (dynamic resolution 50 %, Hold 60 fps on, vegetation on) and Maximum quality (dynamic
 * resolution 70 %, never off, Hold 60 fps on, vegetation on: the best picture that still keeps performance).
 *
 * Only the keys the game supports are written — its profile's rows (drs, fps_steps, mesh_vegetation_cut,
 * dlss_standin, res_preset) and the caps its lists offer, a game on the DLSS stand-in taking the stand-in's mode —
 * so a change made after the pick is the game's own value and stays, and a game whose Resolution presets stand for
 * it keeps its Upscaler and Dynamic resolution rows as stored. A game with no profile gets the cap and the
 * present's modes alone. The values are the pick's intent as stored keys (Prefs' own vocabulary); the caller writes
 * them with each row's own setter, and bundle() returns nothing for an out-of-range pick.
 *
 * No Android classes: TuningProfilesJvmTest runs it on the JVM (dm/tools/tests/test_android_tuning.py is the
 * driver).
 */
final class TuningProfiles {
    private TuningProfiles() {}

    /** The four picks, in the order the list shows them */
    static final String[] NAMES = {"Performance", "Maximum performance", "Balanced", "Maximum quality"};
    static final String[] DETAILS = {
            "60 fps cap, dynamic resolution 40 %, SGSR 1, vegetation off: frame rate first",
            "the limiter off, dynamic resolution 30 %, bilinear, vegetation off: the most frame rate this game can reach",
            "dynamic resolution 50 %, Hold 60 fps, vegetation on: the even trade",
            "dynamic resolution 70 % (never off), Hold 60 fps, vegetation on: the best picture that still keeps performance",
    };

    /** The DRS steps the pick writes, as stored values (Prefs.DRS: 0 = 100 % … 6 = 30 %) */
    static final int DRS_70 = 2, DRS_50 = 4, DRS_40 = 5, DRS_30 = 6;
    /** The upscaler's stored choices (GameUpscaler.MODES: 1 bilinear, 4 SGSR 1) and the stand-in's (DlssTune.MODE_NAMES: 0 GSR 2, 2 bilinear), with the sharpnesses */
    static final int SGSR = 4, BILINEAR = 1, GSR2 = DlssTune.MODE_GSR2, DLSS_BILINEAR = 2;
    static final int SHARP_OFF = 0;

    /** The menu's four items, each carrying its description */
    static String[] menuLabels() {
        String[] out = new String[NAMES.length];
        for (int i = 0; i < NAMES.length; i++) out[i] = NAMES[i] + " (" + DETAILS[i] + ")";
        return out;
    }

    /** The keys the pick writes for this game, in storage order; empty for an out-of-range pick. p null: a game
     *  with no profile — the cap and the present's modes alone. limited/target: the frame limit list's and the
     *  fps_target list's offered stored values (a cap the list does not offer is left alone; Game owned missing on
     *  the frame limit list takes the stored 0, 60 fps, instead). resPresets: the game's Resolution presets stand
     *  for its picture — the Upscaler and Dynamic resolution rows stay as stored */
    static Map<String, Object> bundle(int preset, Profile p, int[] caps, boolean resPresets) {
        Map<String, Object> b = new LinkedHashMap<>();
        if (preset < 0 || preset >= NAMES.length) return b;
        boolean max = preset == 1;
        // The frame rate cap, in the stored values of whichever list the game is on: the frame limit list holds 60
        // fps as the stored 0 (its GAME_OWNED is the limiter off), the fps_target list as 60 itself (its 0 is Game
        // owned). Maximum performance wants the limiter off — GAME_OWNED on the frame limit list, the stored 0 on
        // the fps_target list. Each pick writes the cap only when the list offers the value it wants; Game owned
        // missing on the frame limit list takes the stored 0 (60 fps) instead; a cap the list does not offer is
        // left alone (no fps_cap at all)
        boolean limitList = p != null && FrameRateCaps.limited(p);
        int want = max ? (limitList ? FrameRateCaps.GAME_OWNED : 0) : (limitList ? 0 : 60);   // 60 fps: the stored 0 on the frame limit list, 60 itself on the fps_target list; the limiter off: GAME_OWNED, or the stored 0 on the fps_target list
        if (contains(caps, want)) b.put("fps_cap", want);
        else if (max && contains(caps, 0)) b.put("fps_cap", 0);   // Game owned missing on the frame limit list: the stored 0 (60 fps) instead
        if (p == null) {   // a game with no profile: the present's modes, none of the gated keys
            b.put("ndsr_choice2", SGSR);
            b.put("ndsr_sharp", DlssTune.SHARP_DEFAULT);
            return b;
        }
        if (resPresets) {   // the Resolution presets stand for the picture: Upscaler and Dynamic resolution stay as stored; the frame rate and the vegetation still apply
            if (p.vegetationDetail) b.put("full_vegetation", preset >= 2);
            if (preset >= 2) b.put("hold60", true);
            return b;
        }
        if (p.drs) b.put("drs2", max ? DRS_30 : preset == 0 ? DRS_40 : preset == 2 ? DRS_50 : DRS_70);   // dynamic resolution: 40/30/50/70 %
        if (p.dlss) {   // the DLSS stand-in's game: the stand-in's mode and its sharpness, no ndsr keys; bilinear shows no slider
            b.put("dlss_mode", max ? DLSS_BILINEAR : GSR2);
            if (!max) b.put("dlss_sharp", DlssTune.SHARP_DEFAULT);
        } else if (p.drs) {   // the upscaler row of a dynamic-resolution game: SGSR 1 or bilinear, with the sharpening
            b.put("ndsr_choice2", max ? BILINEAR : SGSR);
            b.put("ndsr_sharp", max ? SHARP_OFF : DlssTune.SHARP_DEFAULT);
        }
        if (p.vegetationDetail) b.put("full_vegetation", preset >= 2);   // Balanced and Maximum quality keep the vegetation on; the other two cut it
        if (preset >= 2 && (p.vegetationDetail || p.drs || p.dlss)) b.put("hold60", true);   // Hold 60 fps on with the picture keys; a bare game keeps it as it is
        return b;
    }

    private static boolean contains(int[] caps, int v) {
        if (caps == null) return false;
        for (int c : caps) if (c == v) return true;
        return false;
    }
}