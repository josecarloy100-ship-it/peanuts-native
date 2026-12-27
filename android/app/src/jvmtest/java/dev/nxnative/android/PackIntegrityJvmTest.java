package dev.nxnative.android;

import android.content.Context;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;

/**
 * PackIntegrity on the JVM, driven by dm/tools/tests/test_android_packintegrity.py (stubs: Context, SharedPreferences, a Prefs with an in-memory store).
 * Checks: a pack without the manifest is not checked; a good one passes; a size that differs, a file gone, a checksum that differs (the code, at the pack's
 * root or in a variant's folder) are told by name; a file the start does not hash (the shader library) at its listed size passes; a manifest that cannot be
 * trusted (a line leaving the pack, a line without its checksum) is refused; and the verdict is kept across starts the way PackCheck.code's is (Verdict):
 * a start whose files are as they were by size and time when the checksums last matched does not hash again.
 * Prints "ok &lt;checks&gt;"; exits non-zero on the first failure.
 */
public final class PackIntegrityJvmTest {
    private static int n;

    static void check(boolean ok, String what) {
        n++;
        if (!ok) { System.out.println("FAIL " + what); System.exit(1); }
    }

    static void write(File f, byte[] b) throws IOException {
        f.getParentFile().mkdirs();
        Files.write(f.toPath(), b);
    }

    static void write(File f, String s) throws IOException { write(f, s.getBytes(StandardCharsets.UTF_8)); }

    static String sha(File f) throws Exception {
        MessageDigest d = MessageDigest.getInstance("SHA-256");
        d.update(Files.readAllBytes(f.toPath()));
        StringBuilder s = new StringBuilder();
        for (byte b : d.digest()) s.append(Character.forDigit((b >> 4) & 0xf, 16)).append(Character.forDigit(b & 0xf, 16));
        return s.toString();
    }

    /** checksums.tsv for the listed files, as scripts/pack_android.py's write_checksums writes it */
    static void manifest(File dir, String... rels) throws Exception {
        StringBuilder sb = new StringBuilder("# relpath\tsha256\tsize\n");
        for (String rel : rels) {
            File f = new File(dir, rel);
            sb.append(rel).append('\t').append(sha(f)).append('\t').append(f.length()).append('\n');
        }
        write(new File(dir, PackIntegrity.MANIFEST), sb.toString());
    }

    /** A pack as the pack step leaves it: the code, the manifest, the shader library, a variant's code */
    static File pack(String name) throws Exception {
        File dir = new File(Files.createTempDirectory("packintegrity_").toFile(), name);
        write(new File(dir, "main.patched.bin"), new byte[] {1, 2, 3, 4, 5, 6, 7, 8});
        write(new File(dir, "main.android.key"), "k target=android\n");
        write(new File(dir, "pack.tsv"), "format\t1\n");
        write(new File(dir, "shaders/v-x/dmsh_vk.lib"), new byte[] {9, 9, 9, 9});
        write(new File(dir, "speedfix60/main.patched.bin"), new byte[] {1, 2, 3, 4, 5, 6, 7, 8});
        manifest(dir, "main.patched.bin", "main.android.key", "pack.tsv", "shaders/v-x/dmsh_vk.lib", "speedfix60/main.patched.bin");
        return dir;
    }

    public static void main(String[] args) throws Exception {
        // no manifest: a pack from before checksums is not checked
        File bare = new File(Files.createTempDirectory("packintegrity_").toFile(), "bare");
        write(new File(bare, "main.patched.bin"), new byte[] {1});
        check(PackIntegrity.problem(bare) == null, "a pack without the manifest");
        check(PackIntegrity.check(new Context() {}, bare) == null, "a pack without the manifest, at a start");

        // a good pack
        File good = pack("good");
        check(PackIntegrity.problem(good) == null, "a good pack");
        check(PackIntegrity.check(new Context() {}, good) == null, "a good pack, at a start");

        // a size that differs
        File size = pack("size");
        write(new File(size, "main.patched.bin"), new byte[] {1, 2, 3});
        String why = PackIntegrity.problem(size);
        check(why != null && why.contains("main.patched.bin"), "a file whose size differs: " + why);

        // a file gone
        File gone = pack("gone");
        check(new File(gone, "pack.tsv").delete(), "the delete");
        why = PackIntegrity.problem(gone);
        check(why != null && why.contains("pack.tsv") && why.contains("missing"), "a file gone: " + why);

        // the code changed at its listed size: the checksum tells it (at the pack's root and in a variant's folder)
        File code = pack("code");
        write(new File(code, "main.patched.bin"), new byte[] {8, 7, 6, 5, 4, 3, 2, 1});
        why = PackIntegrity.problem(code);
        check(why != null && why.contains("main.patched.bin"), "the code changed at its size: " + why);
        File variant = pack("variant");
        write(new File(variant, "speedfix60/main.patched.bin"), new byte[] {8, 7, 6, 5, 4, 3, 2, 1});
        why = PackIntegrity.problem(variant);
        check(why != null && why.contains("speedfix60/main.patched.bin"), "a variant's code changed at its size: " + why);

        // the shader library at its listed size: the start does not hash it (its own digests carry it)
        File lib = pack("lib");
        write(new File(lib, "shaders/v-x/dmsh_vk.lib"), new byte[] {1, 1, 1, 1});
        check(PackIntegrity.problem(lib) == null, "the shader library changed at its size");

        // a manifest that cannot be trusted
        File trust = pack("trust");
        write(new File(trust, PackIntegrity.MANIFEST), "# relpath\tsha256\tsize\n../escape\t" + "0".repeat(64) + "\t1\n");
        why = PackIntegrity.problem(trust);
        check(why != null && why.contains("cannot be trusted"), "a manifest line leaving the pack: " + why);
        File bad = pack("bad");
        write(new File(bad, PackIntegrity.MANIFEST), "main.patched.bin\tnot-a-sha\t8\n");
        why = PackIntegrity.problem(bad);
        check(why != null && why.contains("cannot be trusted"), "a manifest line without its checksum: " + why);

        // the verdict is kept across starts (Verdict, Forgejo #214): files as they were by size and time do not hash again
        File keep = pack("keep");
        check(PackIntegrity.check(new Context() {}, keep) == null, "the first start checks and keeps the verdict");
        File code2 = new File(keep, "main.patched.bin");
        long at = code2.lastModified();
        write(code2, new byte[] {8, 7, 6, 5, 4, 3, 2, 1});   // the same size, a different content…
        code2.setLastModified(at);   // …and the same time: the start's fingerprint is the one the verdict was kept for
        check(PackIntegrity.check(new Context() {}, keep) == null, "a start whose files are as they were does not hash again");
        write(code2, new byte[] {8, 7, 6, 5, 4, 3, 2, 1, 9});   // a size that differs is told even with the verdict kept
        check(PackIntegrity.check(new Context() {}, keep) != null, "a size that differs is told with the verdict kept");

        System.out.println("ok " + n);
    }
}