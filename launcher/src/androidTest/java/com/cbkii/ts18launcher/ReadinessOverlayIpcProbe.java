package com.cbkii.ts18launcher;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.graphics.Bitmap;
import android.os.SystemClock;
import android.widget.FrameLayout;
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Real API29 WindowManager/draw barrier and cross-UID splash coverage, with frame evidence. */
final class ReadinessOverlayIpcProbe {
    static String run(Instrumentation test) throws Exception {
        Activity home = test.startActivitySync(new Intent(test.getTargetContext(), LauncherActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        StartupReadinessLoader[] loader = new StartupReadinessLoader[1];
        CountDownLatch drawn = new CountDownLatch(1);
        int[] area = new int[4];
        File output = new File(test.getTargetContext().getExternalFilesDir(null), "readiness-overlay");
        check(output.isDirectory() || output.mkdirs(), "frame directory unavailable");
        boolean[] fixtureStarted = { false };
        java.lang.reflect.Field maskField = StartupReadinessLoader.class.getDeclaredField("mask");
        maskField.setAccessible(true);
        try {
            test.runOnMainSync(() -> {
                check(StartupMaskFocus.activeTitle.isEmpty(), "production mask is active; probe cannot take ownership");
                FrameLayout root = home.findViewById(android.R.id.content);
                int[] origin = new int[2]; root.getLocationOnScreen(origin);
                area[0] = origin[0]; area[1] = origin[1]; area[2] = root.getWidth(); area[3] = root.getHeight();
                loader[0] = new StartupReadinessLoader(home, root, () -> { });
                loader[0].geometry(0, 0, area[2], area[3]);
                loader[0].show("Preparing fixture", true);
                loader[0].showMask();
                check(loader[0].ownsMask(), "overlay was not attached");
                check(drawn.getCount() == 1, "draw barrier ran before registration");
                loader[0].whenMaskDrawn(drawn::countDown);
            });
            check(drawn.await(5, TimeUnit.SECONDS), "opaque frame was not drawn");
            android.view.View mask = (android.view.View) maskField.get(loader[0]);
            verifySafeArea(test, mask, area);
            sample(test, output, "before-launch.png", area);
            android.content.ComponentName fixture = new android.content.ComponentName(
                    "com.cbkii.ts18launcher.test", MaskFixtureActivity.class.getName());
            check(test.getTargetContext().getPackageManager().getApplicationInfo(fixture.getPackageName(), 0).uid
                    != android.os.Process.myUid(), "fixture does not have a separate UID");
            fixtureStarted[0] = true;
            check(startAndVerify(test, fixture) != home.getTaskId(), "fixture reused the HOME task");
            for (int frame = 0; frame < 12; frame++) {
                SystemClock.sleep(50);
                verifySafeArea(test, mask, area);
                sample(test, output, String.format(java.util.Locale.ROOT, "covered-%02d.png", frame), area);
            }
            // Negative control: the independent fixture really is visible without the
            // mask. Do not mistake a black source or a failed launch for opaque coverage.
            test.runOnMainSync(() -> loader[0].hideMask());
            long revealUntil = SystemClock.elapsedRealtime() + 2000L;
            boolean revealed = false;
            do {
                Bitmap frame = test.getUiAutomation().takeScreenshot();
                if (frame != null) try {
                    revealed = (frame.getPixel(area[0] + area[2] / 4, area[1] + area[3] / 3)
                            & 0x00ffffff) == 0x00ff00ff;
                    if (revealed) saveFrame(output, "fixture-unmasked.png", frame);
                } finally { frame.recycle(); }
                if (!revealed) SystemClock.sleep(50L);
            } while (!revealed && SystemClock.elapsedRealtime() < revealUntil);
            check(revealed, "bright fixture was not visible after mask removal");
            test.runOnMainSync(() -> loader[0].showMask());
            CountDownLatch redrawn = new CountDownLatch(1);
            test.runOnMainSync(() -> loader[0].whenMaskDrawn(redrawn::countDown));
            check(redrawn.await(5, TimeUnit.SECONDS), "mask did not redraw for HOME return");
            verifySafeArea(test, mask, area);
            check(startAndVerify(test, new android.content.ComponentName(test.getTargetContext(), LauncherActivity.class))
                    == home.getTaskId(), "HOME task was replaced");
            test.waitForIdleSync();
            sample(test, output, "home-restored.png", area);
            test.runOnMainSync(() -> loader[0].hide());
            check(StartupMaskFocus.activeTitle.isEmpty(), "mask capability leaked");
            return "PASS API29 opaque draw before cross-UID splash, 12 covered frames, safe-area geometry, visible negative control, HOME and cleanup";
        } finally {
            try {
                if (fixtureStarted[0]) {
                    // Test APK only: remove the fixture even after a failed assertion, then verify
                    // the fixture task is gone and HOME resumes. The broadcast fast path is a
                    // no-op after fixture process death, so start the fixture's finish contract
                    // directly from the shell and confirm removal.
                    android.content.ComponentName fixture = new android.content.ComponentName(
                            "com.cbkii.ts18launcher.test", MaskFixtureActivity.class.getName());
                    shell(test, "am broadcast -a " + MaskFixtureActivity.FINISH + " -p com.cbkii.ts18launcher.test");
                    shell(test, "am start -f 0x10008000 -n " + fixture.flattenToString()
                            + " --ez " + MaskFixtureActivity.EXTRA_FINISH_NOW + " true", 3000L);
                    verifyRemoved(test, fixture);
                    startAndVerify(test, new android.content.ComponentName(test.getTargetContext(), LauncherActivity.class));
                }
            } finally { test.runOnMainSync(() -> { if (loader[0] != null) loader[0].destroy(); }); }
        }
    }

    private static int startAndVerify(Instrumentation test, android.content.ComponentName target) throws Exception {
        String result = shell(test, "am start -W -f 0x10020000 -n " + target.flattenToString());
        check(result.contains("Status: ok") && (result.contains("Activity: " + target.flattenToString())
                || result.contains("Activity: " + target.flattenToShortString())), "Activity not confirmed: " + result);
        java.util.regex.Pattern resumedPattern = java.util.regex.Pattern.compile(
                "(?m)^.*mResumedActivity[:=]\\s*ActivityRecord\\{[^\\r\\n]* (?:"
                + java.util.regex.Pattern.quote(target.flattenToString()) + "|"
                + java.util.regex.Pattern.quote(target.flattenToShortString()) + ") t([0-9]+)\\}");
        String taskState = "";
        long until = SystemClock.elapsedRealtime() + 2000L;
        while (SystemClock.elapsedRealtime() < until) {
            taskState = shell(test, "dumpsys activity activities", until - SystemClock.elapsedRealtime());
            java.util.regex.Matcher resumed = resumedPattern.matcher(taskState);
            if (resumed.find()) return Integer.parseInt(resumed.group(1));
            SystemClock.sleep(Math.min(100L, Math.max(0L, until - SystemClock.elapsedRealtime())));
        }
        File output = new File(test.getTargetContext().getExternalFilesDir(null), "readiness-overlay");
        saveText(new File(output, "activities-" + target.getPackageName() + ".txt"), taskState);
        saveText(new File(output, "windows-" + target.getPackageName() + ".txt"), shell(test, "dumpsys window displays", 1000L));
        StringBuilder relevant = new StringBuilder();
        for (String line : taskState.split("\\n")) if (line.contains("Resumed") || line.contains(target.getPackageName())
                || line.contains("Focused") || line.contains("Permission Denial")) {
            if (relevant.length() < 4000) relevant.append(line).append('\n');
        }
        throw new AssertionError("Expected Activity is not resumed: " + target.flattenToString() + "\n" + relevant);
    }

    /** The fixture task must actually be gone; a silent cleanup failure contaminates later tests. */
    private static void verifyRemoved(Instrumentation test, android.content.ComponentName target) throws Exception {
        long until = SystemClock.elapsedRealtime() + 4000L;
        while (SystemClock.elapsedRealtime() < until) {
            String state = shell(test, "dumpsys activity activities", until - SystemClock.elapsedRealtime());
            if (!state.contains(target.getClassName())) return;
            SystemClock.sleep(Math.min(150L, Math.max(0L, until - SystemClock.elapsedRealtime())));
        }
        throw new AssertionError("fixture task was not removed: " + target.flattenToString());
    }

    private static void saveText(File file, String text) throws Exception {
        try (FileOutputStream stream = new FileOutputStream(file)) { stream.write(text.getBytes("UTF-8")); }
    }

    private static String shell(Instrumentation test, String command) throws Exception {
        return shell(test, command, 10000L);
    }

    private static String shell(Instrumentation test, String command, long timeoutMs) throws Exception {
        String seconds = String.format(java.util.Locale.ROOT, "%.3f", Math.max(1L, timeoutMs) / 1000.0);
        try (java.io.InputStream input = new android.os.ParcelFileDescriptor.AutoCloseInputStream(
                test.getUiAutomation().executeShellCommand("/system/bin/toybox timeout -s KILL " + seconds + " " + command));
             java.io.ByteArrayOutputStream output = new java.io.ByteArrayOutputStream()) {
            byte[] bytes = new byte[1024]; int n;
            while ((n = input.read(bytes)) > 0) {
                check(output.size() + n <= 524288, "fixture command output exceeded bound");
                output.write(bytes, 0, n);
            }
            return output.toString("UTF-8");
        }
    }

    private static void verifySafeArea(Instrumentation test, android.view.View mask, int[] area) {
        test.runOnMainSync(() -> {
            int[] origin = new int[2];
            mask.getLocationOnScreen(origin);
            check(mask.isAttachedToWindow() && mask.isShown(), "mask not attached/visible");
            check(origin[0] == area[0] && origin[1] == area[1]
                            && mask.getWidth() == area[2] && mask.getHeight() == area[3],
                    "actual overlay frame escaped the measured HOME safe area: "
                            + java.util.Arrays.toString(origin) + " "
                            + mask.getWidth() + "x" + mask.getHeight()
                            + " expected " + java.util.Arrays.toString(area));
        });
    }

    private static void saveFrame(File output, String name, Bitmap frame) throws Exception {
        try (FileOutputStream stream = new FileOutputStream(new File(output, name))) {
            check(frame.compress(Bitmap.CompressFormat.PNG, 100, stream), "frame export failed");
        }
    }

    private static void sample(Instrumentation test, File output, String name, int[] area) throws Exception {
        Bitmap frame = test.getUiAutomation().takeScreenshot();
        check(frame != null && area[2] > 0 && area[3] > 0, "frame unavailable");
        try {
            // Preserve evidence even if a pixel assertion fails.
            if (name != null) saveFrame(output, name, frame);
            // Avoid the spinner and cancel affordance; the rest of the mask must be opaque black.
            for (int x : new int[] {20, 35, 65, 80}) for (int y : new int[] {20, 35, 65}) {
                int pixel = frame.getPixel(area[0] + area[2] * x / 100, area[1] + area[3] * y / 100);
                check((pixel & 0x00ffffff) == 0, "foreign splash visible under mask: " + Integer.toHexString(pixel));
            }
            // System bars are outside the app-owned safe area. Their background
            // belongs to the foreground Activity/SystemUI, not the opaque mask.
            // verifySafeArea checks real attached geometry; retain full screenshots
            // (including the bars) rather than require a foreign bar to be black.
        } finally { frame.recycle(); }
    }
    private static void check(boolean ok, String reason) { if (!ok) throw new AssertionError(reason); }
}
