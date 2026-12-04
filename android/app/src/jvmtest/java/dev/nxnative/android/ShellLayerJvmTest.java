package dev.nxnative.android;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * PEANUTS (I71): the vendor layer of the phone's shell on the JVM — the pure half of {@code DeviceShell}. {@code getprop} texts (the real ones of One UI,
 * MIUI, ColorOS…) become a layer name, a vendor and a known-quirks list, for the compatibility matrix (android/TESTING.md "Compatibility matrix").
 * Run by dm/tools/tests/test_android_apilayer.py.
 */
public final class ShellLayerJvmTest {
    private static int bad = 0;

    static void check(boolean ok, String what) {
        if (!ok) { bad++; System.out.println("FAIL: " + what); }
    }

    static boolean has(List<String> l, String s) { return l != null && l.contains(s); }

    /** A getprop map from "key:value" lines (the shape DeviceShell.getpropText parses on the phone). */
    static Map<String, String> getprop(String... lines) {
        Map<String, String> m = new LinkedHashMap<>();
        for (String l : lines) {
            int i = l.indexOf(':');
            if (i > 0) m.put(l.substring(0, i).trim(), l.substring(i + 1).trim());
        }
        return m;
    }

    static DeviceShell.Props props(Map<String, String> m) {
        return m::get;
    }

    public static void main(String[] args) {
        // One UI: ro.build.version.oneui (the version), ro.se.ruleset.version (the ruleset build)
        Map<String, String> one = getprop(
                "ro.build.version.sdk:34", "ro.build.version.release:14", "ro.product.manufacturer:samsung",
                "ro.product.brand:samsung", "ro.product.model:SM-S921B", "ro.product.name:bahia",
                "ro.se.ruleset.version:R800XXU3BXG1", "ro.build.version.oneui:6.1");
        DeviceShell.Layer l1 = DeviceShell.parse(props(one));
        check(l1.layer.equals("One UI 6.1"), "layer from One UI 6.1: " + l1.layer);
        check(l1.vendor.equals("Samsung"), "vendor " + l1.vendor);
        check(has(l1.quirks, "battery-restriction") && has(l1.quirks, "gpu-driver"), "One UI quirks: " + l1.quirks);
        check(l1.model.equals("SM-S921B") && l1.android.equals("Android 14 (SDK 34)"), "model/android: " + l1.model + " / " + l1.android);

        // One UI 7: the layer comes from the version property, not from the ruleset build
        DeviceShell.Layer l2 = DeviceShell.parse(props(getprop(
                "ro.build.version.sdk:35", "ro.build.version.release:15", "ro.product.manufacturer:samsung",
                "ro.se.ruleset.version:S921BXXS4AYY1", "ro.build.version.oneui:7.0")));
        check(l2.layer.equals("One UI 7.0"), "layer from One UI 7.0: " + l2.layer);

        // a Samsung phone whose properties name no One UI version: the ruleset build is still worth a line
        DeviceShell.Layer l3 = DeviceShell.parse(props(getprop(
                "ro.build.version.sdk:31", "ro.build.version.release:12", "ro.product.manufacturer:samsung",
                "ro.product.model:SM-A135F", "ro.se.ruleset.version:A135FXXS3BVK1")));
        check(l3.layer.equals("One UI (ruleset A135FXXS3BVK1)"), "layer from the ruleset: " + l3.layer);
        check(l3.android.equals("Android 12 (SDK 31)"), "android 12 " + l3.android);

        // MIUI/HyperOS: ro.miui.ui.version.name and ro.mi.us
        DeviceShell.Layer l4 = DeviceShell.parse(props(getprop(
                "ro.build.version.sdk:33", "ro.build.version.release:13", "ro.product.manufacturer:Xiaomi",
                "ro.product.model:23049PCD8G", "ro.miui.ui.version.name:V142.0.13.0", "ro.mi.us:14.0.7")));
        check(l4.layer.equals("MIUI/HyperOS V142.0.13.0"), "layer " + l4.layer);
        check(l4.vendor.equals("Xiaomi") && has(l4.quirks, "battery-restriction") && has(l4.quirks, "thermal-limits"), "MIUI vendor/quirks: " + l4.vendor + " " + l4.quirks);

        // ColorOS: ro.build.version.oplus.version
        DeviceShell.Layer l5 = DeviceShell.parse(props(getprop(
                "ro.build.version.sdk:34", "ro.build.version.release:14", "ro.product.manufacturer:OPPO",
                "ro.product.model:PHK110", "ro.build.version.oplus.version:14.0.1")));
        check(l5.layer.equals("ColorOS 14.0.1"), "layer " + l5.layer);
        check(l5.vendor.equals("OPPO") && l5.quirks.equals(java.util.Arrays.asList("battery-restriction")), "ColorOS vendor/quirks: " + l5.vendor + " " + l5.quirks);

        // stock Pixel: no vendor property, nothing special
        DeviceShell.Layer l6 = DeviceShell.parse(props(getprop(
                "ro.build.version.sdk:35", "ro.build.version.release:15", "ro.product.manufacturer:Google",
                "ro.product.model:Pixel 9")));
        check(l6.layer.equals("stock Android 15"), "stock layer " + l6.layer);
        check(l6.vendor.equals("Google") && l6.quirks.isEmpty(), "stock vendor/quirks: " + l6.vendor + " " + l6.quirks);

        // nothing at all (a JVM run, a log): no crash, "?" where the phone would say more
        DeviceShell.Layer l7 = DeviceShell.parse(props(getprop()));
        check(l7.layer.equals("stock Android"), "empty layer " + l7.layer);
        check(l7.model.equals("?") && l7.android.equals("Android ?"), "empty model/android: " + l7.model + " / " + l7.android);
        DeviceShell.Layer l8 = DeviceShell.parse(props(getprop("ro.product.manufacturer:samsung")));
        check(l8.android.contains("?"), "no SDK " + l8.android);
        check(DeviceShell.sanitize("a\nb\tc").equals("a b c"), "sanitize " + DeviceShell.sanitize("a\nb\tc"));
        check(DeviceShell.sanitize(null).equals("?"), "sanitize null");
        check(DeviceShell.sanitize("  ").equals("?"), "sanitize blank");

        // a manufacturer the matrix does not know: still named, no quirks invented
        DeviceShell.Layer l9 = DeviceShell.parse(props(getprop("ro.product.manufacturer:Nothing", "ro.product.model:A065")));
        check(l9.layer.startsWith("stock"), "unknown vendor layer " + l9.layer);
        check(l9.vendor.equals("Nothing") && l9.quirks.isEmpty(), "unknown vendor " + l9.vendor + " " + l9.quirks);

        // the getprop text the phone runs: "[key]: [value]" lines, a missing property an empty value
        Map<String, String> text = DeviceShell.getpropText("[ro.product.manufacturer]: [samsung]\n[ro.build.version.sdk]: [34]\n[ro.build.version.release]: []\nbroken\n");
        check("samsung".equals(text.get("ro.product.manufacturer")) && "34".equals(text.get("ro.build.version.sdk")) && "".equals(text.get("ro.build.version.release")), "getpropText " + text);
        check(!text.containsKey("broken"), "getpropText skips a broken line");

        // the log line of a run's first note
        List<String> lines = new ArrayList<>();
        lines.add(DeviceShell.shellLine(props(one)));
        check(lines.get(0).equals("[nxlaunch] shell: SM-S921B, Android 14 (SDK 34), One UI 6.1, quirks: battery-restriction,gpu-driver"), lines.get(0));
        lines.add(DeviceShell.shellLine(props(getprop("ro.product.manufacturer:Google", "ro.product.model:Pixel 9", "ro.build.version.sdk:35", "ro.build.version.release:15"))));
        check(lines.get(1).equals("[nxlaunch] shell: Pixel 9, Android 15 (SDK 35), stock Android 15"), lines.get(1));

        System.out.println(bad == 0 ? "ok" : bad + " failed");
        if (bad != 0) System.exit(1);
    }
}