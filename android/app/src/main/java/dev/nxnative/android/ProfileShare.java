package dev.nxnative.android;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * PEANUTS (N28): a game's settings as text — the format a profile is shared in. One file a player can send, paste or
 * keep: a head naming the format's version and the app version that wrote it, the game's title ID, a note when
 * there is one, then the settings one a line. A text is a profile of this app version only (another version's text
 * reads as empty rather than half-applied), the game's ID must look like a title ID, a row without a key or a value
 * is left out, and a value keeps its own '='.
 *
 * Pure string code: ProfileShareJvmTest runs it on a JVM (dm/tools/tests/test_android_profile_share.py is the
 * driver). The sharing UI itself (which settings the export offers, where the file goes) was lost with the class;
 * write/parse is the contract it and anything else reads.
 */
final class ProfileShare {
    private ProfileShare() {}

    /** The head of every profile: the format's version, then the app version that wrote it */
    static final String HEAD = "# peanuts profile 1\n";

    /** The text for these settings: head, app, game, note (a row only when there is one), then each setting, one a
     *  line. The map cannot rename the header rows (app/game are this app's and this game's) nor carry an empty key */
    static String write(String appVersion, String titleId, String note, Map<String, String> settings) {
        StringBuilder b = new StringBuilder(HEAD);
        b.append("app=").append(appVersion == null ? "" : appVersion).append('\n');
        b.append("game=").append(titleId == null ? "" : titleId).append('\n');
        if (note != null && !note.isEmpty()) b.append("note=").append(note).append('\n');
        if (settings != null) for (Map.Entry<String, String> e : settings.entrySet()) {
            String k = e.getKey() == null ? "" : e.getKey();
            if (k.isEmpty() || k.equals("app") || k.equals("game") || k.equals("note")) continue;   // the header's own rows
            b.append(k).append('=').append(e.getValue() == null ? "" : e.getValue()).append('\n');
        }
        return b.toString();
    }

    /** The settings the text carries, in the text's order; empty when the text is not a profile of this app version
     *  (no text, no head, another app's, no game row, a game row that is not a title ID, or nothing readable in it) */
    static Map<String, String> parse(String text, String appVersion) {
        Map<String, String> out = new LinkedHashMap<>();
        if (text == null || !text.startsWith(HEAD)) return out;
        for (String row : text.split("\n")) {
            int eq = row.indexOf('=');
            if (eq <= 0 || eq == row.length() - 1) continue;   // no key or no value
            String k = row.substring(0, eq);
            String v = row.substring(eq + 1);
            out.put(k, v);
        }
        String game = out.get("game");
        if (game == null || !game.matches("[0-9A-Fa-f]{16}")) return new LinkedHashMap<>();   // not a profile without a game
        String app = out.get("app");
        if (!out.containsKey("app") || !out.get("app").equals(appVersion)) return new LinkedHashMap<>();   // another app version's text is not one
        return out;
    }
}