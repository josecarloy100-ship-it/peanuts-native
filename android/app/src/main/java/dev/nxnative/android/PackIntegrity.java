package dev.nxnative.android;

import android.content.Context;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.List;

/**
 * PEANUTS (N30): the pack's integrity at a start — checksums.tsv (what Prepare wrote, file by file: relpath,
 * sha256, size; scripts/pack_android.py's write_checksums) against what is really in the pack, so a pack that
 * changed after Prepare (a truncated copy, a bad write, bit rot) is told by name before the game runs instead of
 * mid-play. A pack from before checksums has no manifest and is not checked.
 *
 * The start's check keeps its verdict across starts the way PackCheck.code's is (Verdict): files as they were by
 * size and time when the checksums last matched do not hash again; a size that differs is told even with the
 * verdict kept. Only the files the start cannot do without are hashed (the code and its keys, at the pack's root
 * or in a variant's folder); the rest (the shader library, whose own digests carry it, the tables) pass at their
 * listed size. A manifest that cannot be trusted (a line leaving the pack, a line without its checksum or size)
 * is refused, never followed.
 *
 * PackIntegrityJvmTest runs it on a JVM (dm/tools/tests/test_android_packintegrity.py is the driver).
 */
final class PackIntegrity {
    private PackIntegrity() {}

    static final String MANIFEST = "checksums.tsv";
    private static final String STORE = "packintegrity";
    private static final String REMEDY = "the pack changed after Prepare; prepare the game again to remake it.";

    /** One manifest line: the file's path inside the pack, its sha256, its size */
    static final class Entry {
        final String rel, sha;
        final long size;
        Entry(String rel, String sha, long size) { this.rel = rel; this.sha = sha; this.size = size; }
    }

    /** What is wrong with the pack now, null when it is as checksums.tsv says (or has no manifest): the first file
     *  whose size differs, is gone, or whose checksum differs — by name, with the remedy */
    static String problem(File pack) {
        List<Entry> entries;
        try {
            entries = read(pack);
        } catch (IOException e) {
            return manifestLine(e.getMessage());
        }
        StringBuilder fp = new StringBuilder();
        String why = sizes(pack, entries, fp);
        return why != null ? why : hashes(pack, entries);
    }

    /** The start's check: null when the pack is fine (or has no manifest), else the problem's words. The verdict is
     *  kept across starts (Verdict): files as they were by size and time when the checksums last matched do not
     *  hash again; a size that differs is told even with the verdict kept */
    static String check(Context c, File pack) {
        File manifest = new File(pack, MANIFEST);
        if (!manifest.isFile()) return null;   // a pack from before checksums: not checked
        List<Entry> entries;
        try {
            entries = read(pack);
        } catch (IOException e) {
            return manifestLine(e.getMessage());
        }
        StringBuilder fp = new StringBuilder();
        String why = sizes(pack, entries, fp);
        if (why != null) return why;
        String stamp = Verdict.stamp(fp.toString() + manifest.length() + ":" + manifest.lastModified(), "");
        String slot = Verdict.stamp(pack.getPath(), "slot").substring(0, 24);
        if (Boolean.TRUE.equals(Verdict.read(key -> Prefs.open(c, STORE).getString(key, null), slot, stamp))) return null;   // as it was: no hashing
        why = hashes(pack, entries);
        if (why != null) return why;
        Verdict.keep((k, v) -> Prefs.open(c, STORE).edit().putString(k, v).commit(), slot, stamp, Boolean.TRUE);
        return null;
    }

    /** checksums.tsv as entries: every line's path, sha256 and size. A line without its three, a path leaving the
     *  pack, a checksum that is not 64 hex digits, a size that is not a number: IOException (the manifest cannot be
     *  trusted — the words name the line) */
    private static List<Entry> read(File pack) throws IOException {
        File manifest = new File(pack, MANIFEST);
        List<Entry> out = new ArrayList<>();
        if (!manifest.isFile()) return out;
        String text;
        try {
            text = new String(Files.readAllBytes(manifest.toPath()), StandardCharsets.UTF_8);
        } catch (IOException e) {
            return out;
        }
        for (String line : text.split("\n")) {
            if (line.isEmpty() || line.startsWith("#")) continue;
            String[] f = line.split("\t");
            if (f.length < 3) throw new IOException("a line without its path, checksum and size");
            String rel = f[0];
            if (rel.isEmpty() || rel.startsWith("/") || rel.startsWith("\\") || rel.contains("\\") || !safe(rel))
                throw new IOException("the line \"" + rel + "\" is not a path inside the pack");
            if (f[1].length() != 64) throw new IOException("the line \"" + rel + "\" has no sha256");
            for (int i = 0; i < 64; i++) {
                char ch = f[1].charAt(i);
                if (!((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f')))
                    throw new IOException("the line \"" + rel + "\" has no sha256");
            }
            long size;
            try {
                size = Long.parseLong(f[2]);
            } catch (NumberFormatException e) {
                throw new IOException("the line \"" + rel + "\" has no size");
            }
            out.add(new Entry(rel, f[1], size));
        }
        return out;
    }

    /** A path inside the pack: no ".." segment (a manifest line may not leave it) */
    private static boolean safe(String rel) {
        for (String part : rel.split("/")) if (part.equals("..")) return false;
        return true;
    }

    private static String manifestLine(String what) {
        return "the pack's checksums.tsv cannot be trusted (" + what + "): " + REMEDY;
    }

    /** Every listed file at its listed size (the cheap pass: a missing file or a size that differs is told by
     *  name); the fingerprint of what passed (path:size:mtime, a line each) goes to fp, for the kept verdict. null
     *  when all are as listed */
    private static String sizes(File pack, List<Entry> entries, StringBuilder fp) {
        for (Entry e : entries) {
            File f = new File(pack, e.rel);
            if (!f.isFile()) return "the pack is missing " + e.rel + ", which checksums.tsv lists: " + REMEDY;
            if (f.length() != e.size)
                return "the pack's " + e.rel + " is " + f.length() + " bytes, checksums.tsv says " + e.size + ": " + REMEDY;
            fp.append(e.rel).append(':').append(f.length()).append(':').append(f.lastModified()).append('\n');
        }
        return null;
    }

    /** The files the start cannot do without (critical: the code and its keys, at the pack's root or in a variant's
     *  folder) hashed against the manifest; the rest pass at their listed size (sizes already checked it). null when
     *  all match */
    private static String hashes(File pack, List<Entry> entries) {
        for (Entry e : entries) {
            if (!critical(e.rel)) continue;
            File f = new File(pack, e.rel);
            String sha = sha256(f);
            if (sha == null) return "the pack's " + e.rel + " cannot be read: " + REMEDY;
            if (!sha.equals(e.sha)) return "the pack's " + e.rel + " does not match its checksum: " + REMEDY;
        }
        return null;
    }

    /** The files the start hashes: those without a folder of their own (the pack's root) and the code and keys of
     *  variant folders (.patched.bin, .android.key) — the shader library and the tables pass at their size */
    private static boolean critical(String rel) {
        return rel.indexOf('/') < 0 || rel.endsWith(".patched.bin") || rel.endsWith(".android.key");
    }

    /** The file's sha256 as 64 hex digits, null when it cannot be read */
    private static String sha256(File f) {
        try (InputStream in = new FileInputStream(f)) {
            MessageDigest d = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) d.update(buf, 0, n);
            byte[] digest = d.digest();
            StringBuilder s = new StringBuilder(64);
            for (byte b : digest) s.append(Character.forDigit((b >> 4) & 0xf, 16)).append(Character.forDigit(b & 0xf, 16));
            return s.toString();
        } catch (IOException | NoSuchAlgorithmException e) {
            return null;
        }
    }
}