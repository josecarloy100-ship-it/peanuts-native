package dev.nxnative.android;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * PEANUTS (I71): the vendor layer of the phone's shell, and what each one does that stock Android does not. Samsung's One UI
 * restricts the battery and ships an older GPU driver; Xiaomi's MIUI/HyperOS caps the thermals; OPPO's ColorOS restricts the
 * battery too. The compatibility matrix (docs/compatibility.tsv, android/TESTING.md's "Compatibility matrix") is keyed on what
 * this class names: the layer ("One UI 6.1"), the vendor ("Samsung"), the model, the Android version and the known quirks
 * ("battery-restriction", "gpu-driver", "thermal-limits"). A game's log names the phone with {@link #shellLine}, so a report
 * (Settings › Readiness › Share report, a build log) says which row of the matrix it belongs to.
 *
 * <p>The half that reads properties is pure and runs on the JVM (ShellLayerJvmTest): {@link Props} is the phone's getprop map,
 * or a test's fixture. The phone half runs getprop once ({@link #phoneProps}); everything else takes a {@code Props}. A phone
 * that will not answer reads as nothing: every field falls back, and the shell line still says what is known ("?").
 */
public final class DeviceShell {
    private DeviceShell() {}

    /** A property source: {@code get(key)} returns null when the property is not set. */
    public interface Props { String get(String key); }

    /** What the matrix knows about one phone, as {@link #parse} names it. */
    public static final class Layer {
        public final String layer;
        public final String vendor;
        public final List<String> quirks;
        public final String model;
        public final String android;

        Layer(String layer, String vendor, List<String> quirks, String model, String android) {
            this.layer = layer;
            this.vendor = vendor;
            this.quirks = quirks;
            this.model = model;
            this.android = android;
        }
    }

    /** The known quirks of a vendor, in the order a log line shows them; a vendor the matrix does not know gets none invented. */
    private static List<String> quirksOf(String vendor) {
        switch (vendor) {
            case "Samsung": return new ArrayList<>(Arrays.asList("battery-restriction", "gpu-driver"));
            case "Xiaomi": return new ArrayList<>(Arrays.asList("battery-restriction", "thermal-limits"));
            case "OPPO": return new ArrayList<>(Arrays.asList("battery-restriction"));
            default: return new ArrayList<>();
        }
    }

    /** The layer, the vendor, the model and the Android version of a phone, and its vendor's known quirks. */
    public static Layer parse(Props p) {
        String man = sanitize(p.get("ro.product.manufacturer"));
        String vendor;
        if (man.equalsIgnoreCase("samsung")) vendor = "Samsung";
        else if (man.equalsIgnoreCase("xiaomi") || man.equalsIgnoreCase("redmi") || man.equalsIgnoreCase("poco")) vendor = "Xiaomi";
        else if (man.equalsIgnoreCase("oppo") || man.equalsIgnoreCase("oneplus")) vendor = "OPPO";
        else vendor = man;   // the manufacturer's own word (Google, Nothing, …), or "?" when nothing names one
        String release = sanitize(p.get("ro.build.version.release"));
        String sdk = sanitize(p.get("ro.build.version.sdk"));
        String android = "?".equals(release)
                ? "Android ?"
                : "Android " + release + ("?".equals(sdk) ? "" : " (SDK " + sdk + ")");
        String layer;
        if ("Samsung".equals(vendor)) {
            String oneui = sanitize(p.get("ro.build.version.oneui"));
            String ruleset = sanitize(p.get("ro.se.ruleset.version"));
            // the version property names the layer; the ruleset build is only worth a line when no version is set
            layer = !"?".equals(oneui) ? "One UI " + oneui
                    : !"?".equals(ruleset) ? "One UI (ruleset " + ruleset + ")"
                    : stock(release);
        } else if ("Xiaomi".equals(vendor)) {
            String miui = sanitize(p.get("ro.miui.ui.version.name"));
            String mi = sanitize(p.get("ro.mi.us"));
            layer = !"?".equals(miui) ? "MIUI/HyperOS " + miui
                    : !"?".equals(mi) ? "MIUI/HyperOS " + mi
                    : "MIUI/HyperOS";
        } else if ("OPPO".equals(vendor)) {
            String coloros = sanitize(p.get("ro.build.version.oplus.version"));
            layer = !"?".equals(coloros) ? "ColorOS " + coloros : "ColorOS";
        } else {
            layer = stock(release);
        }
        return new Layer(layer, vendor, quirksOf(vendor), sanitize(p.get("ro.product.model")), android);
    }

    private static String stock(String release) {
        return "?".equals(release) ? "stock Android" : "stock Android " + release;
    }

    /** The "[key]: [value]" lines of a phone's getprop output as a map: a missing property keeps its empty value, a broken line is skipped. */
    public static Map<String, String> getpropText(String text) {
        Map<String, String> m = new LinkedHashMap<>();
        if (text == null) return m;
        for (String line : text.split("\n")) {
            int sep = line.indexOf("]: [");
            if (!line.startsWith("[") || sep < 0 || !line.endsWith("]")) continue;
            m.put(line.substring(1, sep).trim(), line.substring(sep + 4, line.length() - 1));
        }
        return m;
    }

    /** A property for a log line and the matrix: no newlines or tabs, nothing blank, never null. */
    public static String sanitize(String s) {
        if (s == null) return "?";
        String t = s.replace('\n', ' ').replace('\r', ' ').replace('\t', ' ').trim();
        return t.isEmpty() ? "?" : t;
    }

    /** The line a game's log names the phone with: the model, the Android version, the shell layer and the quirks when there are any. */
    public static String shellLine(Props p) {
        Layer l = parse(p);
        return "[nxlaunch] shell: " + l.model + ", " + l.android + ", " + l.layer
                + (l.quirks.isEmpty() ? "" : ", quirks: " + String.join(",", l.quirks));
    }

    /** The phone's own properties: one getprop run. A phone that will not answer gives an empty map — the shell line must never break a start. */
    public static Props phoneProps() {
        StringBuilder sb = new StringBuilder();
        try {
            Process pr = new ProcessBuilder("getprop").start();
            try (BufferedReader r = new BufferedReader(new InputStreamReader(pr.getInputStream()))) {
                String line;
                while ((line = r.readLine()) != null) sb.append(line).append('\n');
            }
            pr.waitFor();
        } catch (Exception ignored) {
            // no getprop (a JVM run, a locked-down shell): everything falls back to "?"
        }
        Map<String, String> m = getpropText(sb.toString());
        return m::get;
    }
}