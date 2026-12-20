package com.dabnsdomain.dbncwallet;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.google.zxing.BarcodeFormat;
import com.google.zxing.EncodeHintType;
import com.google.zxing.common.BitMatrix;
import com.google.zxing.qrcode.QRCodeWriter;
import com.google.zxing.qrcode.decoder.ErrorCorrectionLevel;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.EnumMap;
import java.util.Map;

/** The Dabns Domain look (the same as DBNC Node), amounts, and QR codes. */
final class Ui {
    static final int BG = 0xff1e1a14, PANEL = 0xff2b251c, EDGE = 0xff6b5e4a, TEXT = 0xffd8c8a8,
            BRIGHT = 0xfff3e6c8, MUTED = 0xff9a8d75, GOLD = 0xffffcf3f, BAD = 0xffff9a7a, GOOD = 0xffb5d98a,
            FIELD = 0xff3a3226;

    private Ui() {}

    /**
     * Android 15 and newer draw apps edge to edge: keep the content clear of the status bar,
     * the navigation bar and the keyboard. Older versions already do this by themselves.
     */
    static void fitSystemBars(android.view.View v) {
        if (android.os.Build.VERSION.SDK_INT < 35) return;
        final int l = v.getPaddingLeft(), t = v.getPaddingTop(), r = v.getPaddingRight(), b = v.getPaddingBottom();
        v.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars()
                    | android.view.WindowInsets.Type.displayCutout() | android.view.WindowInsets.Type.ime());
            view.setPadding(l + bars.left, t + bars.top, r + bars.right, b + bars.bottom);
            return insets;
        });
        v.requestApplyInsets();
    }

    static int dp(Context c, float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics());
    }

    static TextView text(Context c, String s, float sp, int color, boolean bold) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setTypeface(Typeface.SERIF, bold ? Typeface.BOLD : Typeface.NORMAL);
        return t;
    }

    static LinearLayout panel(Context c, LinearLayout parent, String title) {
        LinearLayout p = new LinearLayout(c);
        p.setOrientation(LinearLayout.VERTICAL);
        p.setPadding(dp(c, 16), dp(c, 12), dp(c, 16), dp(c, 14));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(PANEL);
        bg.setCornerRadius(dp(c, 14));
        bg.setStroke(dp(c, 2), EDGE);
        p.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(c, 14);
        parent.addView(p, lp);
        if (title != null) {
            TextView h = text(c, title, 18, GOLD, true);
            h.setPadding(0, 0, 0, dp(c, 6));
            p.addView(h);
        }
        return p;
    }

    static TextView row(Context c, LinearLayout panel, String label) {
        LinearLayout r = new LinearLayout(c);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setPadding(0, dp(c, 3), 0, dp(c, 3));
        r.addView(text(c, label, 15, MUTED, false), new LinearLayout.LayoutParams(0, -2, 1));
        TextView v = text(c, "–", 15, BRIGHT, true);
        v.setGravity(Gravity.END);
        r.addView(v, new LinearLayout.LayoutParams(0, -2, 1.6f));
        panel.addView(r);
        return v;
    }

    static Button button(Context c, String label, boolean primary) {
        Button b = new Button(c);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setTypeface(Typeface.SERIF, Typeface.BOLD);
        b.setTextColor(primary ? BG : GOLD);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(primary ? GOLD : PANEL);
        bg.setCornerRadius(dp(c, 12));
        if (!primary) bg.setStroke(dp(c, 2), GOLD);
        b.setBackground(bg);
        b.setPadding(dp(c, 14), dp(c, 10), dp(c, 14), dp(c, 10));
        return b;
    }

    static EditText field(Context c, String hint, int inputType) {
        EditText e = new EditText(c);
        e.setHint(hint);
        e.setHintTextColor(MUTED);
        e.setTextColor(BRIGHT);
        e.setTextSize(16);
        e.setInputType(inputType);
        e.setSingleLine((inputType & InputType.TYPE_TEXT_FLAG_MULTI_LINE) == 0);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(FIELD);
        bg.setCornerRadius(dp(c, 10));
        bg.setStroke(dp(c, 1), EDGE);
        e.setBackground(bg);
        e.setPadding(dp(c, 12), dp(c, 10), dp(c, 12), dp(c, 10));
        return e;
    }

    // ---- amounts ----------------------------------------------------------------------------------

    static final long COIN = 100_000_000L;

    /** 420000000 -> "4.2" */
    static String amount(long sats) {
        BigDecimal d = BigDecimal.valueOf(sats).movePointLeft(8).stripTrailingZeros();
        String s = d.scale() < 0 ? d.setScale(0, RoundingMode.UNNECESSARY).toPlainString() : d.toPlainString();
        return s;
    }

    static long sats(double coins) {
        return BigDecimal.valueOf(coins).movePointRight(8).setScale(0, RoundingMode.HALF_UP).longValueExact();
    }

    /** "1.5" -> 150000000, or -1 if it isn't a valid DBNC amount. */
    static long parseAmount(String text) {
        String t = text.trim().replace(",", ".");
        if (!t.matches("\\d{1,9}(\\.\\d{0,8})?|\\.\\d{1,8}")) return -1;
        try {
            return new BigDecimal(t).movePointRight(8).longValueExact();
        } catch (Exception e) {
            return -1;
        }
    }

    // ---- QR codes -----------------------------------------------------------------------------------

    /** A QR code: dark squares on a light background with a quiet border, as scanners expect. */
    static Bitmap qr(String text, int size) {
        try {
            Map<EncodeHintType, Object> hints = new EnumMap<>(EncodeHintType.class);
            hints.put(EncodeHintType.ERROR_CORRECTION, ErrorCorrectionLevel.M);
            hints.put(EncodeHintType.MARGIN, 2);
            BitMatrix m = new QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, size, size, hints);
            int w = m.getWidth(), h = m.getHeight();
            int[] px = new int[w * h];
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) px[y * w + x] = m.get(x, y) ? 0xff1e1a14 : 0xfffff8e6;
            }
            return Bitmap.createBitmap(px, w, h, Bitmap.Config.ARGB_8888);
        } catch (Exception e) {
            return null;
        }
    }

    /** Reads an address (and amount) from a scanned or pasted "dabncoin:ADDRESS?amount=1.5" link. */
    static String[] parseUri(String text) {
        String t = text.trim();
        String lower = t.toLowerCase(java.util.Locale.ROOT);
        for (String scheme : new String[]{"dabncoin:", "dbnc:"}) {
            if (lower.startsWith(scheme)) { t = t.substring(scheme.length()); break; }
        }
        if (t.startsWith("//")) t = t.substring(2);
        String amount = null;
        int q = t.indexOf('?');
        if (q >= 0) {
            for (String kv : t.substring(q + 1).split("&")) {
                if (kv.startsWith("amount=")) amount = kv.substring(7);
            }
            t = t.substring(0, q);
        }
        // Bech32 addresses may be written in capitals in QR codes.
        if (t.toUpperCase(java.util.Locale.ROOT).equals(t) && t.toLowerCase(java.util.Locale.ROOT).startsWith("dbnc1")) {
            t = t.toLowerCase(java.util.Locale.ROOT);
        }
        return new String[]{t, amount};
    }
}
