package com.cbkii.ts18launcher;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Shared bounded executor for one root-backed navigation experiment. */
abstract class RootNavigationBackend implements NavigationSurfaceBackend {
    private static final long KNOWN_TASK_RECHECK_DELAY_MS = 180L;

    private final Context context;
    private final NavigationRootHelper helper;
    private final ExecutorService executor;
    private final Handler main = new Handler(Looper.getMainLooper());
    private volatile boolean destroyed;
    private volatile long requestedDeadline;
    private long runningDeadline;

    @Override public void setColdLaunchPolicy(String policy) { helper.setColdLaunchPolicy(policy); }
    @Override public void setColdLaunchPolicy(String policy, long consentUntil) {
        helper.setColdLaunchPolicy(policy, consentUntil);
    }
    @Override public void setPresentationEpoch(long epoch) { helper.setPresentationEpoch(epoch); }

    @Override public void setDeadline(long deadline) { requestedDeadline = deadline; }
    private long remaining() { return Math.max(0L, runningDeadline - android.os.SystemClock.elapsedRealtime()); }
    private volatile NavigationHelperResult lastKnownTaskObservation;

    RootNavigationBackend(Context context, String threadName) {
        this.context = context.getApplicationContext();
        helper = new NavigationRootHelper(context);
        executor = Executors.newSingleThreadExecutor(r -> {
            Thread thread = new Thread(r, threadName);
            thread.setDaemon(true);
            return thread;
        });
    }

    @Override public void present(String packageName, String launchComponent,
            NavigationWindowBounds bounds, int taskId, int transactionId, Callback callback) {
        submit(() -> {
            ensureNavigationPermissions(packageName);
            if (taskId > 0) {
                NavigationHelperResult verified = retryKnownTaskMiss(packageName, taskId,
                        "pre-present verify", () -> helper.run("verify-native", packageName,
                                Integer.toString(bounds.left), Integer.toString(bounds.top),
                                Integer.toString(bounds.right), Integer.toString(bounds.bottom),
                                Integer.toString(taskId)));
                if ("TASK_OBSERVATION_UNCERTAIN".equals(verified.code)
                        || "TASK_REPLACED".equals(verified.code)) {
                    android.util.Log.w("TS18Nav", "known task observation uncertain before repair; "
                            + "retaining authority without launching task=" + taskId);
                    return verified;
                }
                if ("LEGITIMATE_FOREIGN_ACTIVITY".equals(verified.code)
                        || "BOOTSTRAP_PENDING".equals(verified.code)
                        || "STARTUP_FOCUS_UNKNOWN".equals(verified.code)) return verified;
                if ("TASK_NOT_FOUND".equals(verified.code)
                        || "TASK_AMBIGUOUS".equals(verified.code)
                        || "COMPONENT_MISMATCH".equals(verified.code)) return verified;
                android.util.Log.i("TS18Nav", "verified mismatch before repair task=" + taskId
                        + " code=" + verified.code);
            }
            NavigationHelperResult result = helper.run("present-native", packageName, launchComponent,
                    Integer.toString(bounds.left), Integer.toString(bounds.top),
                    Integer.toString(bounds.right), Integer.toString(bounds.bottom), taskHint(taskId),
                    Integer.toString(transactionId));
            rememberKnownTask(result, packageName, taskId);
            return result;
        }, callback);
    }

    @Override public void verify(String packageName, NavigationWindowBounds bounds,
            int taskId, Callback callback) {
        submit(() -> {
            ensureNavigationPermissions(packageName);
            return retryKnownTaskMiss(packageName, taskId, "verify", () ->
                    helper.run("verify-native", packageName,
                            Integer.toString(bounds.left), Integer.toString(bounds.top),
                            Integer.toString(bounds.right), Integer.toString(bounds.bottom),
                            taskHint(taskId)));
        }, callback);
    }

    @Override public void resume(String packageName, NavigationWindowBounds bounds,
            int taskId, String homePackage, int homeTaskId, Callback callback) {
        if (taskId <= 0 || homeTaskId <= 0) {
            if (callback != null) callback.onResult(
                    NavigationHelperResult.failure("TASK_AUTHORITY_REQUIRED", ""));
            return;
        }
        submit(() -> retryKnownTaskMiss(packageName, taskId, "resume", () ->
                helper.run("resume-windowed", packageName,
                        Integer.toString(bounds.left), Integer.toString(bounds.top),
                        Integer.toString(bounds.right), Integer.toString(bounds.bottom),
                        Integer.toString(taskId), homePackage, Integer.toString(homeTaskId))), callback);
    }

    @Override public void resumeSplash(String packageName, NavigationWindowBounds bounds, int taskId, int stackId,
            String homePackage, int homeTaskId, Callback callback) {
        // Focus is a single operation. Even a lost receipt only permits subsequent observation.
        submit(() -> helper.run("resume-splash", packageName,
                Integer.toString(bounds.left), Integer.toString(bounds.top),
                Integer.toString(bounds.right), Integer.toString(bounds.bottom),
                Integer.toString(taskId), homePackage, Integer.toString(homeTaskId), Integer.toString(stackId)), callback);
    }

    @Override public void status(String packageName, int taskId, Callback callback) {
        submit(() -> retryKnownTaskMiss(packageName, taskId, "status",
                () -> helper.run("status", packageName, taskHint(taskId))), callback);
    }

    @Override public void returnHome(String packageName, int taskId, String homePackage, int homeTaskId, Callback callback) {
        submit(() -> helper.run("return-home", packageName, Integer.toString(taskId),
                homePackage, Integer.toString(homeTaskId)), callback);
    }

    @Override public void fullscreen(String packageName, String launchComponent, int taskId, Callback callback) {
        submit(() -> {
            ensureNavigationPermissions(packageName);
            // Hint 0 means bounded read-only reacquisition, NOT ordinary package launch.
            NavigationHelperResult resolved = helper.run("status", packageName, taskHint(taskId));
            if (!resolved.success && taskId > 0 && ("TASK_NOT_FOUND".equals(resolved.code)
                    || "TASK_OBSERVATION_UNCERTAIN".equals(resolved.code)))
                resolved = helper.run("status", packageName, "0");
            if (!resolved.success && !"TASK_NOT_FOUND".equals(resolved.code)) return resolved;
            int selected = resolved.success ? resolved.taskId : 0;
            NavigationHelperResult transitioned = helper.run("fullscreen", packageName,
                    taskHint(selected), launchComponent);
            if (!transitioned.success || transitioned.windowingMode != 1) return transitioned;
            android.util.Log.i("TS18Nav", "fullscreen mode verified task=" + transitioned.taskId
                    + " bounds=" + transitioned.bounds + " (WindowManager-owned)");
            return transitioned;
        }, callback);
    }

    @Override public void backgroundFullscreen(String packageName, int taskId,
            String homePackage, int homeTaskId, boolean externalOnly, Callback callback) {
        submit(() -> helper.run("background-fullscreen", packageName, taskHint(taskId),
                homePackage, Integer.toString(homeTaskId), externalOnly ? "1" : "0"), callback);
    }

    @Override public void suspend(String packageName, int taskId, String homePackage,
            int homeTaskId, Callback callback) {
        if (taskId <= 0 || homeTaskId <= 0) {
            if (callback != null) callback.onResult(
                    NavigationHelperResult.failure("TASK_AUTHORITY_REQUIRED", ""));
            return;
        }
        submit(() -> {
            NavigationHelperResult result =
                    helper.parkWindowedTask(packageName, taskId, homePackage, homeTaskId);
            rememberKnownTask(result, packageName, taskId);
            return result;
        }, callback);
    }

    @Override public void destroy() {
        destroyed = true;
        executor.shutdownNow();
        main.removeCallbacksAndMessages(null);
        lastKnownTaskObservation = null;
    }

    private void ensureNavigationPermissions(String packageName) {
        NavigationPermissionBootstrapper.Result result =
                NavigationPermissionBootstrapper.ensureNow(context, packageName, runningDeadline - 500L);
        if (!result.success && result.attempted) {
            android.util.Log.w("TS18NavPerm",
                    "permission mitigation failed open package=" + packageName
                            + " detail=" + result.detail);
        }
    }

    /**
     * A second miss from the same dumpsys/activity parser is not independent evidence of task
     * removal. After the short parser recheck, reuse the helper's independent live-task resolver.
     * Empty Recents history and a service-only process cannot veto a complete ATM absence.
     * When contrary/ambiguous evidence remains, retain the last successfully observed windowed task
     * identity without treating it as a fresh successful verification.
     */
    private NavigationHelperResult retryKnownTaskMiss(
            String packageName, int taskId, String phase, Operation operation) {
        NavigationHelperResult first = operation.run();
        if (taskId > 0 && "TASK_OBSERVATION_UNCERTAIN".equals(first.code) && !destroyed) {
            NavigationHelperResult discovered = helper.run("status", packageName, "0");
            if (isReplacement(discovered, packageName, taskId))
                return NavigationHelperResult.withCode(discovered, "TASK_REPLACED", "read-only reacquisition");
        }
        if (taskId <= 0 || !"TASK_NOT_FOUND".equals(first.code) || destroyed) {
            rememberKnownTask(first, packageName, taskId);
            return first;
        }
        android.util.Log.w("TS18Nav", "transient TASK_NOT_FOUND phase=" + phase
                + " package=" + packageName + " task=" + taskId + " · rechecking parser once");
        try {
            Thread.sleep(Math.min(KNOWN_TASK_RECHECK_DELAY_MS, remaining()));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return NavigationHelperResult.failure("TASK_OBSERVATION_UNCERTAIN", "recheck interrupted");
        }
        if (destroyed) return first;
        NavigationHelperResult second = operation.run();
        if (!"TASK_NOT_FOUND".equals(second.code)) {
            rememberKnownTask(second, packageName, taskId);
            android.util.Log.i("TS18Nav", "known-task recheck phase=" + phase
                    + " package=" + packageName + " task=" + taskId + " code=" + second.code);
            return second;
        }

        NavigationHelperResult live = corroborateKnownTask(packageName, taskId);
        android.util.Log.i("TS18Nav", "known-task corroboration phase=" + phase
                + " package=" + packageName + " task=" + taskId + " evidence=" + live.code
                + " observedTask=" + live.taskId);
        if (!live.success && "TASK_NOT_FOUND".equals(live.code)) return second;
        // The old task can die while another instance has already reached Maps. Preserve the
        // independent identity as a hint only. The controller must observe that exact task again.
        if (isReplacement(live, packageName, taskId))
            return NavigationHelperResult.withCode(live, "TASK_REPLACED", "independent live task");

        String detail = "same-parser miss; independent evidence=" + live.code;
        if ("resume".equals(phase)) {
            // Resume already has a non-mutating foreground-changed path in the controller.
            return NavigationHelperResult.failure("FOREGROUND_CHANGED", detail);
        }
        NavigationHelperResult cached = cachedKnownTask(packageName, taskId);
        if (cached != null) {
            return NavigationHelperResult.withCode(
                    cached, "TASK_OBSERVATION_UNCERTAIN", detail);
        }
        return NavigationHelperResult.failure("TASK_OBSERVATION_UNCERTAIN", detail);
    }

    private static boolean isReplacement(NavigationHelperResult live, String packageName, int taskId) {
        return live.success && live.taskId > 0 && live.taskId != taskId
                && live.userId == AndroidUserId.current() && live.displayId == 0
                && (live.windowingMode == 1 || live.windowingMode == 5)
                && packageName.equals(live.packageName) && live.component.startsWith(packageName + "/")
                && live.component.length() > packageName.length() + 1;
    }

    private NavigationHelperResult corroborateKnownTask(String packageName, int taskId) {
        // Explicitly bypass the broker: shell status inspects Activity dumps, Recents and stacks.
        // Repeating getAllStackInfos is persistence over time, not independent absence evidence.
        if (!safePackage(packageName) || taskId <= 0 || remaining() < 1500L || destroyed)
            return NavigationHelperResult.failure("TASK_OBSERVATION_UNCERTAIN", "corroboration unavailable");
        return helper.run("status-shell", packageName, "0");
    }

    private static boolean safePackage(String packageName) {
        return packageName != null && packageName.matches("[A-Za-z0-9._]+")
                && packageName.indexOf('.') > 0;
    }

    private void rememberKnownTask(NavigationHelperResult result, String packageName, int taskId) {
        if (result == null || !result.success || result.taskId <= 0
                || result.windowingMode != 5 || !packageName.equals(result.packageName)) return;
        if (taskId > 0 && result.taskId != taskId) return;
        lastKnownTaskObservation = result;
    }

    private NavigationHelperResult cachedKnownTask(String packageName, int taskId) {
        NavigationHelperResult cached = lastKnownTaskObservation;
        if (cached == null || !cached.success || cached.taskId != taskId
                || cached.windowingMode != 5 || !packageName.equals(cached.packageName)) return null;
        return cached;
    }

    private static String taskHint(int taskId) {
        return Integer.toString(taskId > 0 ? taskId : 0);
    }

    private void submit(Operation operation, Callback callback) {
        if (destroyed) {
            if (callback != null) callback.onResult(
                    NavigationHelperResult.failure("DESTROYED", ""));
            return;
        }
        final long deadline = requestedDeadline > 0L ? requestedDeadline
                : android.os.SystemClock.elapsedRealtime() + 12000L;
        final long epoch = helper.presentationEpoch();
        executor.execute(() -> {
            runningDeadline = deadline;
            NavigationHelperResult result;
            try {
                if (destroyed || remaining() < 1500L)
                    result = NavigationHelperResult.failure("ACTION_TIMEOUT", "before backend admission");
                else if (!helper.beginOperation(deadline, epoch))
                    result = NavigationHelperResult.failure("STALE_PRESENTATION", "before backend admission");
                else result = operation.run();
                if (remaining() == 0L) result = NavigationHelperResult.withCode(result, "ACTION_TIMEOUT", "backend deadline");
            } catch (RuntimeException e) {
                result = NavigationHelperResult.failure("BACKEND_EXCEPTION",
                        e.getClass().getSimpleName());
            }
            NavigationHelperResult delivered = result;
            if (destroyed) return;
            main.post(() -> {
                if (!destroyed && callback != null) callback.onResult(delivered);
            });
        });
    }

    private interface Operation { NavigationHelperResult run(); }
}
