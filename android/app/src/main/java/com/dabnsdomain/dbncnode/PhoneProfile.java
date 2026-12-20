package com.dabnsdomain.dbncnode;

import android.app.ActivityManager;
import android.content.Context;
import android.os.Build;

import java.io.BufferedReader;
import java.io.FileReader;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.TreeMap;

/**
 * Looks at the phone (its CPU clusters and memory) and suggests how to mine on it.
 *
 * Phone chips mix fast cores with slower power-saving ones. RandomX gains almost nothing from the
 * power-saving cores while they make the phone hotter, so the suggestion is one thread per fast
 * core, leaving the efficient cores for the node and the phone. Fast mode needs a 2 GB dataset in
 * memory (about 5 times faster than light mode), so it is suggested from about 5 GB of memory.
 */
final class PhoneProfile {
    /** Memory (bytes) from which fast mode is suggested: 2.1 GB dataset + node + Android. */
    static final long FAST_MODE_RAM = 5_000_000_000L;
    /** Below this, fast mode isn't offered at all. */
    static final long FAST_MODE_MIN_RAM = 3_800_000_000L;

    String name;          // "Galaxy S24 Ultra"
    String chip;          // "SM8650" or "" when unknown
    int cores;
    int fastCores;
    int efficientCores;
    List<Double> clustersGhz = new ArrayList<>();   // fastest first, e.g. [3.4, 3.1, 2.96, 2.27]
    long ramBytes;
    int suggestedThreads;
    boolean suggestFast;
    boolean fastAllowed;
    String reason;

    private PhoneProfile() {}

    static PhoneProfile detect(Context ctx) {
        PhoneProfile p = new PhoneProfile();
        p.name = friendlyName(Build.MANUFACTURER, Build.MODEL);
        p.chip = friendlyChip(Build.VERSION.SDK_INT >= 31 ? Build.SOC_MODEL : null, Build.HARDWARE, cpuinfoHardware());
        p.cores = Runtime.getRuntime().availableProcessors();

        // Group the cores by their top speed.
        TreeMap<Long, Integer> byFreq = new TreeMap<>();
        for (int i = 0; i < p.cores; i++) {
            long khz = readLong("/sys/devices/system/cpu/cpu" + i + "/cpufreq/cpuinfo_max_freq");
            if (khz > 0) byFreq.merge(khz, 1, Integer::sum);
        }
        int known = 0;
        for (int n : byFreq.values()) known += n;
        if (byFreq.size() >= 2 && known == p.cores) {
            p.efficientCores = byFreq.firstEntry().getValue();
            p.fastCores = p.cores - p.efficientCores;
        } else {
            // One kind of core (or the speeds can't be read): use half, so the phone stays cool.
            p.fastCores = byFreq.size() == 1 ? p.cores : 0;
            p.efficientCores = 0;
        }
        for (Long khz : byFreq.descendingKeySet()) p.clustersGhz.add(Math.round(khz / 10_000.0) / 100.0);

        ActivityManager am = ctx.getSystemService(ActivityManager.class);
        ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
        am.getMemoryInfo(mi);
        p.ramBytes = mi.totalMem;
        p.fastAllowed = p.ramBytes >= FAST_MODE_MIN_RAM;
        p.suggestFast = p.ramBytes >= FAST_MODE_RAM;

        if (p.efficientCores > 0) {
            p.suggestedThreads = Math.max(1, p.fastCores);
            p.reason = "One thread for each of the " + p.fastCores + " fast cores; the " + p.efficientCores
                    + " power-saving cores are left for the node and the phone.";
        } else {
            p.suggestedThreads = Math.max(1, p.cores / 2);
            p.reason = "Half of the " + p.cores + " cores, so the node and the phone stay responsive and cooler.";
        }
        p.reason += p.suggestFast
                ? " Fast mode, because the phone has enough memory for RandomX's 2 GB dataset."
                : " Light mode, because fast mode needs about 2 GB of free memory.";
        return p;
    }

    /** "8 cores: 6 fast, 2 power-saving · 12 GB" */
    String summary() {
        String c = efficientCores > 0
                ? cores + " cores: " + fastCores + " fast, " + efficientCores + " power-saving"
                : cores + " cores";
        return c + " · " + Math.round(ramBytes / 1e9) + " GB";
    }

    /** The "Hardware" line of /proc/cpuinfo, e.g. "Qualcomm Technologies, Inc SDM845" (may be empty). */
    private static String cpuinfoHardware() {
        try (BufferedReader r = new BufferedReader(new FileReader("/proc/cpuinfo"))) {
            String line;
            while ((line = r.readLine()) != null) {
                if (line.startsWith("Hardware")) return line.substring(line.indexOf(':') + 1).trim();
            }
        } catch (Exception ignored) {
        }
        return "";
    }

    /** "SM8650" -> "Snapdragon 8 Gen 3", "exynos7904" -> "Exynos 7904", "qcom" + "SDM845" -> "Snapdragon 845". */
    static String friendlyChip(String socModel, String hardware, String cpuinfo) {
        String[] candidates = {socModel, cpuinfo, hardware};
        String[][] snapdragon = {
                {"SM8750", "Snapdragon 8 Elite"}, {"SM8650", "Snapdragon 8 Gen 3"}, {"SM8635", "Snapdragon 8s Gen 3"},
                {"SM8550", "Snapdragon 8 Gen 2"}, {"SM8475", "Snapdragon 8+ Gen 1"}, {"SM8450", "Snapdragon 8 Gen 1"},
                {"SM8350", "Snapdragon 888"}, {"SM8250", "Snapdragon 865"}, {"SM8150", "Snapdragon 855"},
                {"SDM845", "Snapdragon 845"}, {"MSM8998", "Snapdragon 835"}, {"MSM8996", "Snapdragon 820"},
                {"SM7325", "Snapdragon 778G"}, {"SM7250", "Snapdragon 765G"}, {"SM7150", "Snapdragon 730"},
                {"SM6225", "Snapdragon 680"}, {"SM6125", "Snapdragon 665"}, {"SDM660", "Snapdragon 660"},
                {"SDM450", "Snapdragon 450"},
        };
        for (String c : candidates) {
            if (c == null || c.isEmpty()) continue;
            String u = c.toUpperCase(Locale.ROOT);
            for (String[] k : snapdragon) if (u.contains(k[0])) return k[1];
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("EXYNOS\\s*(\\d{4})").matcher(u);
            if (m.find()) return "Exynos " + m.group(1);
            m = java.util.regex.Pattern.compile("\\b(?:MT|MEDIATEK\\s*MT)(\\d{4})").matcher(u);
            if (m.find()) return "MediaTek MT" + m.group(1);
            if (u.startsWith("GS1") || u.startsWith("ZUMA")) return "Google Tensor";
        }
        for (String c : candidates) {
            if (c == null || c.isEmpty() || "unknown".equalsIgnoreCase(c)) continue;
            if (c.equalsIgnoreCase("qcom") || c.toLowerCase(Locale.ROOT).contains("qualcomm")) return "Snapdragon";
            return c;
        }
        return "";
    }

    private static long readLong(String path) {
        try (BufferedReader r = new BufferedReader(new FileReader(path))) {
            return Long.parseLong(r.readLine().trim());
        } catch (Exception e) {
            return -1;
        }
    }

    /** Samsung model numbers to the names people know; others as reported. */
    static String friendlyName(String maker, String model) {
        String m = model == null ? "" : model.toUpperCase(Locale.ROOT);
        String[][] known = {
                {"SM-S928", "Galaxy S24 Ultra"}, {"SM-S926", "Galaxy S24+"}, {"SM-S921", "Galaxy S24"},
                {"SM-S918", "Galaxy S23 Ultra"}, {"SM-S916", "Galaxy S23+"}, {"SM-S911", "Galaxy S23"},
                {"SM-S938", "Galaxy S25 Ultra"}, {"SM-S936", "Galaxy S25+"}, {"SM-S931", "Galaxy S25"},
                {"SM-N960", "Galaxy Note 9"}, {"SM-N970", "Galaxy Note 10"}, {"SM-N975", "Galaxy Note 10+"},
                {"SM-N981", "Galaxy Note 20"}, {"SM-N986", "Galaxy Note 20 Ultra"},
                {"SM-A205", "Galaxy A20"}, {"SM-A305", "Galaxy A30"}, {"SM-A505", "Galaxy A50"},
                {"SM-G960", "Galaxy S9"}, {"SM-G965", "Galaxy S9+"}, {"SM-G973", "Galaxy S10"}, {"SM-G975", "Galaxy S10+"},
        };
        for (String[] k : known) if (m.startsWith(k[0])) return k[1];
        String brand = maker == null ? "" : maker.substring(0, 1).toUpperCase(Locale.ROOT) + maker.substring(1);
        return model == null ? brand : model.toLowerCase(Locale.ROOT).startsWith(brand.toLowerCase(Locale.ROOT)) ? model : brand + " " + model;
    }
}
