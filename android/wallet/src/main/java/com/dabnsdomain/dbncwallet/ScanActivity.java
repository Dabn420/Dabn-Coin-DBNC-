package com.dabnsdomain.dbncwallet;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.hardware.Camera;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.google.zxing.BarcodeFormat;
import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.MultiFormatReader;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.Result;
import com.google.zxing.common.HybridBinarizer;

import java.util.Collections;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;

/** Scans a QR code with the camera and returns its text (an address or a dabncoin: link). */
@SuppressWarnings("deprecation") // android.hardware.Camera works on every phone the wallet supports
public class ScanActivity extends Activity implements SurfaceHolder.Callback, Camera.PreviewCallback {
    static final String EXTRA_TEXT = "text";
    private Camera camera;
    private SurfaceView preview;
    private FrameLayout frame;
    private volatile boolean busy, done;
    private volatile int frameW, frameH;
    private final MultiFormatReader reader = new MultiFormatReader();

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        Map<DecodeHintType, Object> hints = new EnumMap<>(DecodeHintType.class);
        hints.put(DecodeHintType.POSSIBLE_FORMATS, Collections.singletonList(BarcodeFormat.QR_CODE));
        hints.put(DecodeHintType.TRY_HARDER, Boolean.TRUE);
        reader.setHints(hints);

        frame = new FrameLayout(this);
        frame.setBackgroundColor(Ui.BG);
        preview = new SurfaceView(this);
        frame.addView(preview, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        View box = new View(this);
        GradientDrawable g = new GradientDrawable();
        g.setStroke(dp(3), Ui.GOLD);
        g.setCornerRadius(dp(18));
        box.setBackground(g);
        frame.addView(box, new FrameLayout.LayoutParams(dp(250), dp(250), Gravity.CENTER));

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.VERTICAL);
        bar.setGravity(Gravity.CENTER_HORIZONTAL);
        bar.setPadding(dp(20), dp(16), dp(20), dp(28));
        bar.setBackgroundColor(0xcc1e1a14);
        TextView t = new TextView(this);
        t.setText("Point the camera at a DBNC address QR code");
        t.setTextColor(Ui.BRIGHT);
        t.setTextSize(16);
        t.setTypeface(Typeface.SERIF);
        t.setGravity(Gravity.CENTER);
        bar.addView(t);
        Button cancel = new Button(this);
        cancel.setText("Cancel");
        cancel.setAllCaps(false);
        cancel.setTextColor(Ui.BG);
        cancel.setTypeface(Typeface.SERIF, Typeface.BOLD);
        GradientDrawable cb = new GradientDrawable();
        cb.setColor(Ui.GOLD);
        cb.setCornerRadius(dp(12));
        cancel.setBackground(cb);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(160), -2);
        lp.topMargin = dp(12);
        bar.addView(cancel, lp);
        cancel.setOnClickListener(v -> finish());
        frame.addView(bar, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        Ui.fitSystemBars(bar);
        setContentView(frame);
        preview.getHolder().addCallback(this);
    }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    @Override protected void onResume() {
        super.onResume();
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, 7);
        } else if (preview.getHolder().getSurface().isValid()) {
            openCamera(preview.getHolder());
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            if (preview.getHolder().getSurface().isValid()) openCamera(preview.getHolder());
        } else {
            Toast.makeText(this, "The wallet needs the camera to scan QR codes.", Toast.LENGTH_LONG).show();
            finish();
        }
    }

    @Override protected void onPause() {
        closeCamera();
        super.onPause();
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) openCamera(holder);
    }

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) { }

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        closeCamera();
    }

    private void openCamera(SurfaceHolder holder) {
        if (camera != null) return;
        try {
            int id = 0;
            Camera.CameraInfo info = new Camera.CameraInfo();
            for (int i = 0; i < Camera.getNumberOfCameras(); i++) {
                Camera.getCameraInfo(i, info);
                if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) { id = i; break; }
            }
            Camera.getCameraInfo(id, info);
            camera = Camera.open(id);
            Camera.Parameters p = camera.getParameters();
            Camera.Size best = null;
            for (Camera.Size s : p.getSupportedPreviewSizes()) {
                if (s.width <= 1920 && s.height <= 1080 && (best == null || s.width * s.height > best.width * best.height)) best = s;
            }
            if (best != null) p.setPreviewSize(best.width, best.height);
            List<String> modes = p.getSupportedFocusModes();
            if (modes.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) {
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            } else if (modes.contains(Camera.Parameters.FOCUS_MODE_AUTO)) {
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_AUTO);
            }
            camera.setParameters(p);
            int degrees = new int[]{0, 90, 180, 270}[getWindowManager().getDefaultDisplay().getRotation() % 4];
            int orient = (info.orientation - degrees + 360) % 360;
            camera.setDisplayOrientation(orient);
            Camera.Size ps = camera.getParameters().getPreviewSize();
            frameW = ps.width;
            frameH = ps.height;
            fitPreview(ps, orient);
            camera.setPreviewDisplay(holder);
            camera.setPreviewCallback(this);
            camera.startPreview();
        } catch (Exception e) {
            Toast.makeText(this, "Could not open the camera: " + e.getMessage(), Toast.LENGTH_LONG).show();
            closeCamera();
            finish();
        }
    }

    /** Sizes the preview so the picture isn't stretched (fills the width, centred). */
    private void fitPreview(Camera.Size size, int orient) {
        int w = frame.getWidth() > 0 ? frame.getWidth() : getResources().getDisplayMetrics().widthPixels;
        int h = frame.getHeight() > 0 ? frame.getHeight() : getResources().getDisplayMetrics().heightPixels;
        boolean turned = orient == 90 || orient == 270;
        double aspect = turned ? (double) size.width / size.height : (double) size.height / size.width;
        int ph = (int) (w * aspect);
        int pw = w;
        if (ph < h) { ph = h; pw = (int) (h / aspect); }
        preview.setLayoutParams(new FrameLayout.LayoutParams(pw, ph, Gravity.CENTER));
    }

    private void closeCamera() {
        if (camera == null) return;
        try {
            camera.setPreviewCallback(null);
            camera.stopPreview();
        } catch (Exception ignored) {
        }
        camera.release();
        camera = null;
    }

    @Override public void onPreviewFrame(byte[] data, Camera cam) {
        if (busy || done || camera == null) return;
        busy = true;
        final int w = frameW, h = frameH;
        if (w <= 0 || data.length < w * h) { busy = false; return; }
        final byte[] frameData = data.clone();
        new Thread(() -> {
            try {
                PlanarYUVLuminanceSource src = new PlanarYUVLuminanceSource(frameData, w, h, 0, 0, w, h, false);
                Result r = reader.decodeWithState(new BinaryBitmap(new HybridBinarizer(src)));
                if (r != null && !done) {
                    done = true;
                    runOnUiThread(() -> {
                        setResult(RESULT_OK, new Intent().putExtra(EXTRA_TEXT, r.getText()));
                        finish();
                    });
                }
            } catch (Exception ignored) {
                // no QR code in this frame
            } finally {
                reader.reset();
                busy = false;
            }
        }).start();
    }
}
