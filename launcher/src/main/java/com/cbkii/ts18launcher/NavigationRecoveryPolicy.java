package com.cbkii.ts18launcher;

/** Bounded HOME-only recovery budget; resets on a real HOME return or explicit Retry. */
final class NavigationRecoveryPolicy {
    private static final long[] DELAYS_MS = {500L, 1500L, 3000L};
    private static final long BUDGET_MS = 45000L;
    private long startedAt = -1L;
    private int attempts;
    private int bootstrapObservations;
    private boolean splashFocusRequested;

    void reset() { startedAt = -1L; attempts = 0; bootstrapObservations = 0; splashFocusRequested = false; }
    void start(long now) { if (startedAt < 0L) startedAt = now; }
    long deadline(long now) { start(now); return startedAt + BUDGET_MS; }
    boolean expired(long now) { return startedAt >= 0L && now >= startedAt + BUDGET_MS; }
    int observations() { return attempts + bootstrapObservations; }

    boolean claimSplashFocus() {
        if (splashFocusRequested) return false;
        splashFocusRequested = true;
        return true;
    }

    long nextDelay(String code, long now) {
        // A verified existing bootstrap task is an acknowledged setup phase, not
        // another cold launch attempt. Observe it within the same absolute budget.
        if ("BOOTSTRAP_PENDING".equals(code)) {
            if (bootstrapObservations >= 8) return -1L;
            long delay = Math.min(5000L, 1500L * (bootstrapObservations + 1));
            if (expired(now + delay)) return -1L;
            start(now); bootstrapObservations++; return delay;
        }
        if (!recoverable(code) || attempts >= DELAYS_MS.length) return -1L;
        if (startedAt < 0L) startedAt = now;
        long delay = DELAYS_MS[attempts];
        if (now - startedAt + delay >= BUDGET_MS) return -1L;
        attempts++;
        return delay;
    }

    static boolean recoverable(String code) {
        if (code == null) return false;
        switch (code) {
            case "TASK_OBSERVATION_UNCERTAIN": case "TASK_NOT_FOUND": case "TASK_REPLACED":
            case "STARTUP_FOCUS_UNKNOWN": case "LEGITIMATE_FOREIGN_ACTIVITY":
            case "FOREGROUND_CHANGED": case "TASK_STATE_UNREADABLE": case "COMPONENT_UNKNOWN": case "BOOTSTRAP_PENDING":
            case "LAUNCH_PENDING": case "PHASE_TIMEOUT": case "PRESENTATION_UNCONFIRMED":
            case "NO_RESPONSE":
                return true;
            default: return false;
        }
    }

    static boolean ordinaryFullscreenAllowed(String code) {
        return "ROOT_UNAVAILABLE".equals(code) || "ROOT_REQUIRED".equals(code)
                || "INSTALL_TIMEOUT".equals(code) || "FREEFORM_LAUNCH_UNSUPPORTED".equals(code)
                || "FULLSCREEN_LAUNCH_UNSUPPORTED".equals(code)
                // The driver is in one of Maps' own screens: open Maps normally, never latch.
                || "USER_ACTIVITY".equals(code);
    }
}
