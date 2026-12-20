package com.dabnsdomain.dbncnode;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

/** Chip names as the Mining panel shows them, from what the user's phones report. */
public class PhoneProfileTest {
    @Test public void chipNames() {
        // Galaxy Note 9 (US): Android 10 has no SOC_MODEL; Build.HARDWARE is "qcom".
        assertEquals("Snapdragon 845", PhoneProfile.friendlyChip(null, "qcom", "Qualcomm Technologies, Inc SDM845"));
        // Galaxy S24 Ultra: SOC_MODEL on Android 12+.
        assertEquals("Snapdragon 8 Gen 3", PhoneProfile.friendlyChip("SM8650", "qcom", ""));
        // Galaxy A20.
        assertEquals("Exynos 7904", PhoneProfile.friendlyChip(null, "exynos7904", ""));
        assertEquals("Snapdragon", PhoneProfile.friendlyChip(null, "qcom", ""));
        assertEquals("MediaTek MT6765", PhoneProfile.friendlyChip("MT6765", "mt6765", ""));
        assertEquals("", PhoneProfile.friendlyChip(null, "unknown", ""));
    }

    @Test public void phoneNames() {
        assertEquals("Galaxy Note 9", PhoneProfile.friendlyName("samsung", "SM-N960U"));
        assertEquals("Galaxy S24 Ultra", PhoneProfile.friendlyName("samsung", "SM-S928U"));
        assertEquals("Galaxy A20", PhoneProfile.friendlyName("samsung", "SM-A205U"));
        assertEquals("Google Pixel 8", PhoneProfile.friendlyName("Google", "Pixel 8"));
    }
}
