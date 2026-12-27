package dev.nxnative.android;

import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/**
 * PEANUTS (N28): the sharing UI — the rows a game's Advanced section gets ("Share profile" and "Import profile")
 * and what they do. The file is the text ProfileShare writes (a profile of this app version, for this game); the
 * export goes through the system's share sheet (a file the player can send, paste or keep), the import is a picked
 * file read back through ProfileShare.parse — a text of another app version or of another game reads as empty, and
 * nothing is applied.
 *
 * The rows live in GameSettings (its Advanced section); the format is ProfileShare's contract, tested on the JVM
 * (ProfileShareJvmTest via dm/tools/tests/test_android_profile_share.py).
 */
final class ProfileShareUi {
    private ProfileShareUi() {}

    /** The "Share profile" row's action: this game's settings as a profile text, through the share sheet */
    static void share(MainActivity a, Game g) {
        String text = Prefs.exportProfile(a, g.titleId, null);
        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_SUBJECT, "Peanuts profile — " + g.name + " (" + g.titleId + ")");
        send.putExtra(Intent.EXTRA_TEXT, text);
        a.startActivity(Intent.createChooser(send, "Share the profile"));
    }

    /** The "Import profile" row's action: the player picks a profile text file, it is read back and applied to this game */
    static void importProfile(MainActivity a, Game g) {
        Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        pick.addCategory(Intent.CATEGORY_OPENABLE);
        pick.setType("*/*");
        try {
            a.startActivityForResult(pick, REQUEST_IMPORT);
        } catch (android.content.ActivityNotFoundException x) {
            toast(a, "No file picker on this device");
        }
    }

    /** The pick's result: read the file, apply what it carries to this game (a text of another app version or game
     *  reads as empty, and nothing is applied); says how many settings arrived */
    static void importResult(MainActivity a, Game g, int requestCode, Intent data) {
        if (requestCode != REQUEST_IMPORT || data == null || data.getData() == null) return;
        Uri uri = data.getData();
        String text;
        try (BufferedReader r = new BufferedReader(new InputStreamReader(a.getContentResolver().openInputStream(uri), StandardCharsets.UTF_8))) {
            StringBuilder b = new StringBuilder();
            String line;
            while ((line = r.readLine()) != null) { if (b.length() > 0) b.append('\n'); b.append(line); }
            text = b.toString();
        } catch (Exception x) {
            toast(a, "That file cannot be read");
            return;
        }
        java.util.Map<String, String> parsed = ProfileShare.parse(text, BuildConfig.VERSION_NAME);
        if (parsed.isEmpty()) {
            toast(a, "Not a profile of this app version for this game");
            return;
        }
        int n = Prefs.importProfile(a, g.titleId, parsed);
        toast(a, n + (n == 1 ? " setting imported" : " settings imported") + " — " + g.name);
    }

    /** The request code the pick goes out under (MainActivity.onActivityResult passes it to importResult) */
    static final int REQUEST_IMPORT = 71;

    private static void toast(Context c, String what) { Toast.makeText(c, what, Toast.LENGTH_SHORT).show(); }
}