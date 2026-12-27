package com.cbkii.ts18launcher;

import android.app.Activity;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.provider.Settings;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.LinearLayout;

/** Opaque, bounded visual mask. Readiness and launch authority remain in the coordinator. */
final class StartupReadinessLoader {
    private final Activity activity;
    private final FrameLayout root;
    private final Runnable dismiss;
    private final int[] screen = new int[2];
    private FrameLayout.LayoutParams homeLayout;
    private FrameLayout homePanel, mask;
    private final WindowManager windows;
    private final Rect bounds = new Rect();
    private String title = "";
    private final java.util.List<TextView> statuses = new java.util.ArrayList<>();
    private boolean visible, attached, overlayFailed, destroyed;
    private Runnable drawn;

    StartupReadinessLoader(Activity activity, FrameLayout root, Runnable dismiss) {
        this.activity = activity;
        this.root = root;
        this.dismiss = dismiss;
        windows = (WindowManager) activity.getApplicationContext().getSystemService(Activity.WINDOW_SERVICE);
    }

    // Most HOME entries need neither staging nor an overlay. Build the two presentations
    // together only on first use, before the draw barrier and any external launch.
    private void ensureContent() {
        if (homePanel != null) return;
        homePanel = content(dismiss);
        homePanel.setVisibility(View.GONE);
        if (homeLayout == null) root.addView(homePanel);
        else root.addView(homePanel, homeLayout);
        mask = content(dismiss);
        // Constrain the opaque window itself to the app's measured safe area. OEM clock and
        // navigation surfaces must not depend on their z-order relative to an app underlay.
        mask.setBackgroundColor(0xff000000);
    }

    private FrameLayout content(Runnable dismiss) {
        FrameLayout panel = new FrameLayout(activity) {
            @Override protected void dispatchDraw(android.graphics.Canvas canvas) {
                super.dispatchDraw(canvas);
                if (this == mask && attached && drawn != null) {
                    Runnable callback = drawn; drawn = null;
                    postOnAnimation(callback);
                }
            }
            @Override public boolean dispatchKeyEvent(KeyEvent event) {
                if (event.getKeyCode() == KeyEvent.KEYCODE_BACK) {
                    if (event.getAction() == KeyEvent.ACTION_UP && !event.isCanceled()) dismiss.run();
                    return true;
                }
                return super.dispatchKeyEvent(event);
            }
        };
        panel.setFocusableInTouchMode(true);
        panel.setClickable(true);
        panel.setBackgroundColor(AutomotiveUi.color(activity, R.color.ui_black));
        LinearLayout progress = new LinearLayout(activity);
        progress.setOrientation(LinearLayout.VERTICAL);
        progress.setGravity(Gravity.CENTER);
        ProgressBar spinner = new ProgressBar(activity);
        spinner.setIndeterminate(true);
        int size = AutomotiveUi.dimen(activity, R.dimen.driver_target_min);
        progress.addView(spinner, new LinearLayout.LayoutParams(size, size));
        TextView status = new TextView(activity);
        statuses.add(status);
        status.setTextColor(0xffffffff);
        status.setTextSize(20);
        status.setGravity(Gravity.CENTER);
        status.setPadding(size / 2, size / 3, size / 2, size / 3);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        progress.addView(status);
        panel.addView(progress, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER));
        android.widget.Button cancel = new android.widget.Button(activity);
        cancel.setText(R.string.startup_loader_dismiss);
        cancel.setAllCaps(false);
        cancel.setTextColor(0xffffffff);
        cancel.setBackground(AutomotiveUi.interactiveBackground(activity, false));
        cancel.setOnClickListener(v -> dismiss.run());
        FrameLayout.LayoutParams button = new FrameLayout.LayoutParams(size * 3, size,
                Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        panel.addView(cancel, button);
        return panel;
    }

    void geometry(int x, int y, int width, int height) {
        if (destroyed) return;
        if (width <= 0 || height <= 0) {
            homeLayout = null;
            hide();
            return;
        }
        boolean changed = homeLayout == null || homeLayout.width != width || homeLayout.height != height
                || homeLayout.leftMargin != x || homeLayout.topMargin != y;
        if (changed) {
            homeLayout = new FrameLayout.LayoutParams(width, height);
            homeLayout.leftMargin = x;
            homeLayout.topMargin = y;
            if (homePanel != null) homePanel.setLayoutParams(homeLayout);
        }
        if (!attached) return;
        root.getLocationOnScreen(screen);
        if (changed || screen[0] + x != bounds.left || screen[1] + y != bounds.top) hideMask();
    }

    void show(String status, boolean homeVisible) {
        if (destroyed) return;
        ensureContent();
        for (TextView label : statuses)
            if (!status.contentEquals(label.getText())) label.setText(status);
        boolean entering = homeVisible && homePanel.getVisibility() != View.VISIBLE;
        visible = true;
        int visibility = homeVisible ? View.VISIBLE : View.GONE;
        if (homePanel.getVisibility() != visibility) homePanel.setVisibility(visibility);
        if (entering) { homePanel.bringToFront(); homePanel.requestFocus(); }
    }

    boolean canMask() {
        try { return !destroyed && !overlayFailed && windows != null && homeLayout != null && Settings.canDrawOverlays(activity); }
        catch (RuntimeException unavailable) { return false; }
    }

    boolean ownsMask() { return attached && title.equals(StartupMaskFocus.activeTitle); }

    void showMask() {
        if (!visible || attached || !canMask()) return;
        try {
            // The root can move without a change in local insets between measuring HOME
            // and admitting the overlay. Use the current screen origin for the window.
            if (!root.isAttachedToWindow()) return;
            root.getLocationOnScreen(screen);
            int left = screen[0] + homeLayout.leftMargin;
            int top = screen[1] + homeLayout.topMargin;
            bounds.set(left, top, left + homeLayout.width, top + homeLayout.height);
            android.util.DisplayMetrics display = new android.util.DisplayMetrics();
            windows.getDefaultDisplay().getRealMetrics(display);
            if (bounds.left < 0 || bounds.top < 0
                    || display.widthPixels < bounds.right || display.heightPixels < bounds.bottom)
                throw new IllegalStateException("display bounds unavailable");
            mask.setPadding(0, 0, 0, 0);
            WindowManager.LayoutParams layout = new WindowManager.LayoutParams(bounds.width(), bounds.height(),
                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                    PixelFormat.OPAQUE);
            layout.gravity = Gravity.TOP | Gravity.LEFT;
            layout.x = bounds.left; layout.y = bounds.top;
            // A delayed worker must not inherit a subsequent attachment of the same view.
            title = "TS18Ready_" + android.os.Process.myUid() + "_"
                    + java.util.UUID.randomUUID().toString().replace("-", "");
            layout.setTitle(title);
            mask.setVisibility(View.VISIBLE);
            windows.addView(mask, layout);
            attached = true;
            StartupMaskFocus.activeTitle = title;
            MediaEventTrace.record("startup-loader", "mask-attached", title + " bounds=" + bounds);
            mask.requestFocus();
        } catch (RuntimeException denied) {
            // addView can have succeeded before a later request (such as focus) failed.
            // Keep ownership until the same teardown path has revoked input and removed it.
            overlayFailed = true;
            attached = attached || mask.isAttachedToWindow();
            hideMask();
            MediaEventTrace.record("startup-loader", "overlay-unavailable", denied.getClass().getSimpleName());
        }
    }

    void whenMaskDrawn(Runnable callback) {
        if (!attached || !canMask()) { callback.run(); return; }
        drawn = callback;
        mask.invalidate();
    }

    void hideMask() {
        if (mask == null) return;
        Runnable abandoned = drawn;
        drawn = null;
        if (title.equals(StartupMaskFocus.activeTitle)) StartupMaskFocus.activeTitle = "";
        if (attached) {
            // Revoke input/launch authority even when WMS removal cannot be confirmed.
            mask.setVisibility(View.GONE);
            try {
                windows.removeViewImmediate(mask);
                attached = false;
                MediaEventTrace.record("startup-loader", "mask-removed", title);
            } catch (RuntimeException gone) {
                attached = mask.isAttachedToWindow();
                overlayFailed = true; // never create a duplicate after uncertain removal
                MediaEventTrace.record("startup-loader", "mask-removal-unconfirmed",
                        title + " attached=" + attached + " type=" + gone.getClass().getSimpleName());
            }
        }
        if (abandoned != null) abandoned.run();
    }
    void hide() {
        visible = false;
        if (homePanel != null) homePanel.setVisibility(View.GONE);
        hideMask();
    }

    void destroy() {
        destroyed = true;
        hide();
        if (homePanel != null && homePanel.getParent() == root) root.removeView(homePanel);
    }
}
