package com.cbkii.ts18launcher;

import android.annotation.SuppressLint;
import android.content.ComponentName;
import android.content.res.Configuration;
import android.graphics.Rect;
import android.os.Build;
import android.os.Process;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.List;

/**
 * API-29-only app_process entry point. No vendor-state writes. Its only Activity start is
 * reacquire-recent: the explicit-user, claim-guarded resumption of one exact retained
 * Recents task, preserving its task identity exactly as SystemUI Recents would.
 */
public final class NavTaskBridge {
    private NavTaskBridge() { }

    private static final java.util.regex.Pattern FOCUSED_COMPONENT = java.util.regex.Pattern.compile(
            "Window\\{[^\\s{}]+ u(\\d+) ([A-Za-z0-9_.$]+/[A-Za-z0-9_.$]+)\\}");

    // This method runs only in root app_process, never in the launcher app UID.
    // API-29 hidden-service access is intentional; runtime refusal stays UNKNOWN.
    @SuppressLint({"BlockedPrivateApi", "PrivateApi"})
    public static void main(String[] args) {
        try {
            if (Build.VERSION.SDK_INT != 29 || Process.myUid() != 0)
                throw new IllegalStateException("API29_ROOT_REQUIRED");
            if (args.length == 1 && "serve".equals(args[0])) { serve(); return; }
            if (args.length < 4) throw new IllegalArgumentException("BAD_ARGUMENT");
            String action = args[0], pkg = args[2];
            int user = Integer.parseInt(args[1]), hint = Integer.parseInt(args[3]);
            if (!pkg.matches("[A-Za-z0-9_]+(?:\\.[A-Za-z0-9_]+)+") || user < 0 || hint < 0)
                throw new IllegalArgumentException("BAD_IDENTITY");
            Class<?> atm = Class.forName("android.app.ActivityTaskManager");
            Object service = atm.getDeclaredMethod("getService").invoke(null);
            Class<?> api = Class.forName("android.app.IActivityTaskManager");
            Method stacks = api.getMethod("getAllStackInfos");
            if ("recent-task".equals(action) || "reacquire-recent".equals(action)) {
                retainedRecent(action, args, service, api, stacks, pkg, user, hint);
                return;
            }
            Task observed = resolve(stacks.invoke(service), pkg, user, hint);
            if (observed == null) { System.out.println("NONE"); return; }
            if (!"status".equals(action)) {
                if (!"mode".equals(action) && !"probe-mode".equals(action)
                        && !"clear-fullscreen-bounds".equals(action) && !"verify-fullscreen".equals(action))
                    throw new IllegalArgumentException("BAD_ACTION");
                if (hint <= 0 || args.length != 6)
                    throw new IllegalArgumentException("TASK_AUTHORITY_REQUIRED");
                int mode = Integer.parseInt(args[4]);
                boolean toTop = "1".equals(args[5]);
                if ((mode != 1 && mode != 5) || !("0".equals(args[5]) || toTop))
                    throw new IllegalArgumentException("BAD_MODE");
                // Q changes the owning stack's mode. Never change another task with it.
                if (observed.taskCount != 1 || observed.display != 0 || observed.activityType != 1)
                    throw new IllegalStateException("TASK_STACK_NOT_EXCLUSIVE");
                if (observed.foreignTop) throw new IllegalStateException("LEGITIMATE_FOREIGN_ACTIVITY");
                if ("unknown".equals(observed.component))
                    throw new IllegalStateException("TOP_ACTIVITY_UNOBSERVED");
                // Background promotion must not resize a Maps screen opened since
                // the shell snapshot. Recheck the top Activity at the mutation.
                if ("mode".equals(action) && mode == 1 && !toTop && "app.organicmaps.incar".equals(pkg))
                    requireMap(observed);
                if ("verify-fullscreen".equals(action)) {
                    requireFullscreenGeometry(observed);
                } else if ("clear-fullscreen-bounds".equals(action)) {
                    if (observed.mode != 1 || mode != 1 || toTop)
                        throw new IllegalStateException("FULLSCREEN_AUTHORITY_REQUIRED");
                    // API29 resizeStack(null) removes compact override bounds. Never use a
                    // display-sized non-null rectangle or touch a shared/foreign stack.
                    Method resize = api.getMethod("resizeStack", int.class, Rect.class,
                            boolean.class, boolean.class, boolean.class, int.class);
                    // Fullscreen tasks reject resizeTask on the exact TS18 firmware. A
                    // correct inherited rectangle needs no write; only clear stale stack
                    // bounds, and require fresh geometry after any accepted transaction.
                    if (!fullscreenGeometry(observed)) {
                        resize.invoke(service, observed.stack, null, false, false, false, -1);
                        // The shell caller performs bounded geometry readback; an accepted
                        // clear may still be propagating through WMS at this instant.
                    }
                } else {
                    Method setMode;
                    try {
                        setMode = api.getMethod("setTaskWindowingMode", int.class, int.class, boolean.class);
                    } catch (NoSuchMethodException unavailable) {
                        // Only this pre-dispatch outcome permits the explicit fullscreen compatibility path.
                        // A refusal, invocation error or lost reply cannot establish that no change ran.
                        if (!"mode".equals(action) || mode != 1 || !toTop) throw unavailable;
                        System.out.println("UNSUPPORTED MODE_METHOD");
                        System.exit(4);
                        return;
                    }
                    if ("probe-mode".equals(action)) { mode = observed.mode; toTop = false; }
                    setMode.invoke(service, observed.id, mode, toTop);
                }
                observed = resolve(stacks.invoke(service), pkg, user, hint);
                if (observed == null || observed.mode != mode)
                    throw new IllegalStateException("MODE_NOT_VERIFIED");
            }
            System.out.println(observed.record());
        } catch (Exception e) {
            Throwable cause = e instanceof InvocationTargetException
                    ? ((InvocationTargetException) e).getTargetException() : e;
            String message = String.valueOf(cause.getMessage()).replaceAll("[\\r\\n\\s]+", "_");
            System.out.println("UNKNOWN " + cause.getClass().getSimpleName() + " "
                    + message.substring(0, Math.min(180, message.length())));
            System.exit(1);
        }
    }

    private static final java.util.concurrent.atomic.AtomicLong EPOCH = new java.util.concurrent.atomic.AtomicLong();
    private static final class Request {
        final long id, deadline, epoch;
        final String[] fields;
        final String maskTitle;
        String taskEvidence = "";
        String foregroundEvidence = "";
        Request(String[] line) {
            id = Long.parseLong(line[1]); deadline = Long.parseLong(line[2]); epoch = Long.parseLong(line[3]);
            String tail = line[line.length - 1];
            maskTitle = StartupMaskFocus.validTitle(tail) ? tail : "";
            fields = java.util.Arrays.copyOfRange(line, 4, line.length - (maskTitle.isEmpty() ? 0 : 1));
            long now = android.os.SystemClock.elapsedRealtime();
            if (id <= 0 || epoch < 0 || deadline <= now || deadline - now > 60000L)
                throw new IllegalArgumentException("BAD_DEADLINE");
        }
        Request() { id = deadline = epoch = -1L; fields = new String[0]; maskTitle = ""; }
        void current() {
            if (android.os.SystemClock.elapsedRealtime() >= deadline) throw new IllegalStateException("PHASE_TIMEOUT");
            if (epoch != EPOCH.get()) throw new IllegalStateException("STALE_PRESENTATION");
        }
    }

    /** Private stdin/stdout inherited from the authorised su caller. One worker, bounded queue. */
    private static void serve() throws Exception {
        final java.util.concurrent.ArrayBlockingQueue<Request> requests = new java.util.concurrent.ArrayBlockingQueue<>(2);
        final java.util.concurrent.atomic.AtomicBoolean closed = new java.util.concurrent.atomic.AtomicBoolean();
        Thread reader = new Thread(() -> {
            try (java.io.BufferedReader input = new java.io.BufferedReader(new java.io.InputStreamReader(System.in, java.nio.charset.StandardCharsets.UTF_8))) {
                String line;
                while ((line = input.readLine()) != null) {
                    if (line.length() > 2048) break;
                    String[] fields = line.split("\t");
                    if (fields.length == 2 && "EPOCH".equals(fields[0])) EPOCH.set(Long.parseLong(fields[1]));
                    else if (fields.length >= 6 && fields.length <= 16 && "REQUEST".equals(fields[0])) {
                        Request request = new Request(fields);
                        if (!requests.offer(request)) System.out.println("TS18_RESULT " + request.id + " FAIL code=ROOT_BUSY");
                    } else break;
                }
            } catch (java.io.IOException | RuntimeException unavailable) { /* Idle timeout closes root. */ }
            finally { closed.set(true); requests.offer(new Request()); }
        }, "ts18-root-input");
        reader.setDaemon(true); reader.start();
        System.out.println("TS18_READY"); System.out.flush();
        Request request;
        while ((request = requests.poll(60L, java.util.concurrent.TimeUnit.SECONDS)) != null) {
            if (request.id < 0) return;
            String result;
            try { result = transition(request); }
            catch (Exception error) {
                Throwable cause = error instanceof InvocationTargetException ? ((InvocationTargetException) error).getTargetException() : error;
                String code = error instanceof NoSuchMethodException ? "BRIDGE_API_UNSUPPORTED" : String.valueOf(cause.getMessage());
                if (!code.matches("[A-Z_]{1,80}")) code = "ROOT_TRANSACTION_UNCERTAIN";
                result = "FAIL code=" + code + request.taskEvidence + request.foregroundEvidence;
            }
            System.out.println("TS18_RESULT " + request.id + " " + result); System.out.flush();
            if (closed.get() && requests.isEmpty()) return;
        }
    }

    @SuppressLint({"BlockedPrivateApi", "PrivateApi"})
    private static String transition(Request request) throws Exception {
        request.current();
        String[] a = request.fields;
        if (a.length == 2 && "compact-consent".equals(a[0])) {
            int user = Integer.parseInt(a[1]);
            boolean enabled = NavCompactConsent.read(user);
            request.current();
            return "OK code=COMPACT_CONSENT_" + (enabled ? "ENABLED" : "DISABLED")
                    + " user=" + user + " package=app.organicmaps.incar phase=persistent-consent";
        }
        if (a.length == 2 && "observe".equals(a[0])) {
            int expectedUser = Integer.parseInt(a[1]);
            Object service = Class.forName("android.app.ActivityTaskManager").getDeclaredMethod("getService").invoke(null);
            Object focused = Class.forName("android.app.IActivityTaskManager").getMethod("getFocusedStackInfo").invoke(service);
            if (focused == null) throw new IllegalStateException("STARTUP_FOCUS_UNKNOWN");
            int[] ids = (int[]) focused.getClass().getField("taskIds").get(focused);
            if (ids == null || ids.length != 1 || ids[0] <= 0) throw new IllegalStateException("STARTUP_FOCUS_UNKNOWN");
            foreground(request, focused, ids[0], ids[0], expectedUser, false);
            ComponentName component = (ComponentName) focused.getClass().getField("topActivity").get(focused);
            return "OK code=FOREGROUND user=" + expectedUser + " task=" + ids[0] + " component=" + component.flattenToString();
        }
        if ((a.length == 4 && "status".equals(a[0]))
                || (a.length == 8 && "verify-native".equals(a[0]))) {
            int user = Integer.parseInt(a[1]);
            String pkg = a[2];
            int hint = Integer.parseInt(a[a.length - 1]);
            if (user < 0 || hint < 0 || !"app.organicmaps.incar".equals(pkg))
                throw new IllegalArgumentException("BAD_IDENTITY");
            Object service = Class.forName("android.app.ActivityTaskManager").getDeclaredMethod("getService").invoke(null);
            Object raw = Class.forName("android.app.IActivityTaskManager").getMethod("getAllStackInfos").invoke(service);
            Task task = resolve(raw, pkg, user, hint);
            if (task == null) return "FAIL code=TASK_NOT_FOUND provenance=ATM_STACK scope=live_stacks expectedTask=" + hint;
            // Read-only verbs report the task as it is, exactly as the shell helper does. They do
            // not judge HOME (a launcher Settings or drawer screen on top is legitimate) and they
            // accept any Activity of the navigation package: the driver may be in its settings.
            // Bootstrap and HOME state are enforced by the verbs that change something.
            if ("verify-native".equals(a[0])) requireParkable(task);
            if ("verify-native".equals(a[0])) {
                Rect wanted = new Rect(Integer.parseInt(a[3]), Integer.parseInt(a[4]),
                        Integer.parseInt(a[5]), Integer.parseInt(a[6]));
                if (hint <= 0 || wanted.isEmpty()) throw new IllegalArgumentException("BAD_BOUNDS");
                if (task.mode != 5) return "FAIL code=WINDOWING_MODE_MISMATCH";
                if (task.bounds == null) return "FAIL code=TASK_OBSERVATION_UNCERTAIN";
                if (!wanted.equals(task.bounds)) return "FAIL code=BOUNDS_MISMATCH";
            }
            return "OK code=" + ("status".equals(a[0]) ? "STATUS" : "VERIFIED_NATIVE")
                    + " user=" + user + " package=" + pkg + " task=" + task.id + " stack=" + task.stack
                    + " component=" + task.component + " display=" + task.display + " windowingMode=" + task.mode
                    + " bounds=" + (task.bounds == null ? "unknown" : task.bounds.left + "," + task.bounds.top
                        + "," + task.bounds.right + "," + task.bounds.bottom)
                    + " launched=0 method=N2 phase=task-observation visible=" + task.visibility()
                    + " drawn=unknown provenance=ATM_STACK overrideBounds=unknown baseComponent=" + task.baseComponent;
        }
        if (a.length < 6) throw new IllegalArgumentException("BAD_ARGUMENT");
        String action = a[0], pkg = a[2];
        int user = Integer.parseInt(a[1]);
        int taskId, homeId;
        Rect target = null;
        boolean sourceReturn = "startup-home".equals(action) && a.length == 7;
        boolean continueSplash = "resume-splash".equals(action) && a.length == 11;
        if (continueSplash || ("resume-windowed".equals(action) && a.length == 10)) {
            taskId = Integer.parseInt(a[7]); homeId = Integer.parseInt(a[9]);
            if (!"com.cbkii.ts18launcher".equals(a[8])) throw new IllegalArgumentException("BAD_HOME_PACKAGE");
            target = new Rect(Integer.parseInt(a[3]), Integer.parseInt(a[4]), Integer.parseInt(a[5]), Integer.parseInt(a[6]));
            if (target.left < 0 || target.top < 0 || target.right <= target.left || target.bottom <= target.top
                    || target.right > 16384 || target.bottom > 16384) throw new IllegalArgumentException("BAD_BOUNDS");
        } else if (sourceReturn) {
            taskId = Integer.parseInt(a[4]); homeId = Integer.parseInt(a[6]);
            boolean auxio = "com.tw.media".equals(pkg) && "com.tw.media/org.oxycblt.auxio.MainActivity".equals(a[3]);
            boolean radio = "com.navimods.radio".equals(pkg) && a[3].startsWith(pkg + "/")
                    && a[3].matches("[A-Za-z0-9_.$]+/[A-Za-z0-9_.$]+");
            if ((!auxio && !radio) || !"com.cbkii.ts18launcher".equals(a[5]))
                throw new IllegalArgumentException("BAD_IDENTITY");
        } else if ((("return-home".equals(action) || "park-windowed".equals(action)) && a.length == 6)
                || ("background-fullscreen".equals(action) && a.length == 7)) {
            taskId = Integer.parseInt(a[3]); homeId = Integer.parseInt(a[5]);
            if (!"com.cbkii.ts18launcher".equals(a[4])) throw new IllegalArgumentException("BAD_HOME_PACKAGE");
        } else throw new IllegalArgumentException("BAD_ACTION");
        if ((!sourceReturn && !"app.organicmaps.incar".equals(pkg)) || user < 0 || taskId <= 0 || homeId <= 0 || homeId == taskId)
            throw new IllegalArgumentException("BAD_IDENTITY");
        Object service = Class.forName("android.app.ActivityTaskManager").getDeclaredMethod("getService").invoke(null);
        Class<?> api = Class.forName("android.app.IActivityTaskManager");
        Method stacks = api.getMethod("getAllStackInfos");
        Method focused = api.getMethod("getFocusedStackInfo");
        Method focus = api.getMethod("setFocusedTask", int.class);
        Method mode = api.getMethod("setTaskWindowingMode", int.class, int.class, boolean.class);
        Method resize = api.getMethod("resizeTask", int.class, Rect.class, int.class);
        Method clear = api.getMethod("resizeStack", int.class, Rect.class, boolean.class, boolean.class, boolean.class, int.class);
        Task task = resolve(stacks.invoke(service), pkg, user, taskId);
        if (task == null) return "FAIL code=TASK_NOT_FOUND";
        request.taskEvidence = task.evidence("before");
        Task home = resolve(stacks.invoke(service), "com.cbkii.ts18launcher", user, homeId);
        requireHome(home);
        if (continueSplash) {
            // A stopped splash cannot finish its foreground-only handoff. Only unpark
            // a proven hidden compact entry behind our exact, unmasked HOME window.
            // No start, mode change, resize, claim release or assertion of map readiness.
            int expectedStack = Integer.parseInt(a[10]);
            requireHiddenSplash(task, expectedStack, target);
            if (!request.maskTitle.isEmpty()) throw new IllegalStateException("FOREGROUND_CHANGED");
            foreground(request, focused.invoke(service), homeId, homeId, user, false);
            Object latest = stacks.invoke(service);
            requireHome(resolve(latest, "com.cbkii.ts18launcher", user, homeId));
            Task current = resolve(latest, pkg, user, 0);
            requireHiddenSplash(current, expectedStack, target);
            if (current.id != taskId || !current.component.equals(task.component)
                    || !current.baseComponent.equals(task.baseComponent))
                throw new IllegalStateException("TASK_AUTHORITY_CHANGED");
            Object front = focused.invoke(service);
            requireFocusedTask(front, homeId, user);
            ComponentName top = (ComponentName) front.getClass().getField("topActivity").get(front);
            if (top == null || !homeComponent(top.flattenToString()))
                throw new IllegalStateException("FOREGROUND_CHANGED");
            request.current();
            focus.invoke(service, taskId);
            // The Activity may have advanced before the readback. A subsequent
            // independent status and fresh renderer evidence still own readiness.
            request.current();
            Object after = focused.invoke(service);
            requireFocusedTask(after, taskId, user);
            return "OK code=SPLASH_FOCUSED user=" + user + " package=" + pkg
                    + " task=" + taskId + " stack=" + expectedStack + " display=0 launched=0 method=N2";
        }
        if (sourceReturn) {
            if (task.display != 0 || task.taskCount != 1 || task.activityType != 1 || task.mode != 1 || task.foreignTop
                    || !a[3].equals(task.component)) throw new IllegalStateException("TASK_AUTHORITY_CHANGED");
        } else if ("park-windowed".equals(action)) requireParkable(task);
        else requireMap(task);
        boolean departure = "background-fullscreen".equals(action);
        // A task already in freeform has no mode mutation. Keep the fresh foreground
        // checks immediately before resize and focus, without probing twice before either.
        boolean alreadyCompact = "resume-windowed".equals(action) && task.mode == 5;
        if (!alreadyCompact) foreground(request, focused.invoke(service), taskId, homeId, user, departure);
        if ("return-home".equals(action) || "park-windowed".equals(action) || sourceReturn) {
            if ("park-windowed".equals(action) && task.mode != 5)
                throw new IllegalStateException("SUSPEND_MODE_MISMATCH");
            // Unknown geometry cannot be verified afterwards, so refuse before HOME is focused.
            if ("park-windowed".equals(action) && task.bounds == null)
                throw new IllegalStateException("BOUNDS_UNKNOWN");
            Rect parkedBounds = task.bounds == null ? null : new Rect(task.bounds.left, task.bounds.top,
                    task.bounds.right, task.bounds.bottom);
            int parkedStack = task.stack;
            request.current(); focus.invoke(service, homeId);
            if ("park-windowed".equals(action)) {
                request.current();
                task = resolve(stacks.invoke(service), pkg, user, taskId);
                requireParkable(task);
                requireHome(resolve(stacks.invoke(service), "com.cbkii.ts18launcher", user, homeId));
                if (task.mode != 5 || task.stack != parkedStack || parkedBounds == null
                        || !parkedBounds.equals(task.bounds)) throw new IllegalStateException("GEOMETRY_NOT_VERIFIED");
                foreground(request, focused.invoke(service), homeId, homeId, user, false);
                return "OK code=SUSPENDED user=" + user + " package=" + pkg + " task=" + task.id
                        + " stack=" + task.stack + " component=" + task.component + " display=0 windowingMode=5 bounds="
                        + task.bounds.left + "," + task.bounds.top + "," + task.bounds.right + "," + task.bounds.bottom
                        + " launched=0 method=N2 phase=park-verified visible=" + task.visibility() + " drawn=unknown";
            }
            if (sourceReturn) {
                requireHome(resolve(stacks.invoke(service), "com.cbkii.ts18launcher", user, homeId));
                Task after = resolve(stacks.invoke(service), pkg, user, taskId);
                if (after == null || !task.component.equals(after.component) || after.display != 0
                        || after.mode != 1 || after.activityType != 1 || after.foreignTop)
                    throw new IllegalStateException("TASK_AUTHORITY_CHANGED");
                foreground(request, focused.invoke(service), homeId, homeId, user, false);
            }
            return "OK code=" + (sourceReturn ? "STARTUP_HOME_RESTORED" : "park-windowed".equals(action) ? "SUSPENDED" : "HOME_RETURNED");
        }
        if (departure) {
            request.current();
            if (task.mode != 1) mode.invoke(service, taskId, 1, false);
            task = awaitMap(request, service, stacks, pkg, user, taskId);
            if (task.mode != 1) throw new IllegalStateException("WINDOWING_MODE_MISMATCH");
            foreground(request, focused.invoke(service), taskId, homeId, user, true);
            if (!fullscreenGeometry(task)) {
                request.current(); clear.invoke(service, task.stack, null, false, false, false, -1);
            }
        } else {
            request.current();
            boolean wasFullscreen = task.mode == 1;
            if (task.mode != 5) mode.invoke(service, taskId, 5, false);
            task = awaitMap(request, service, stacks, pkg, user, taskId);
            if (alreadyCompact && task.mode != 5) throw new IllegalStateException("TASK_AUTHORITY_CHANGED");
            if (!target.equals(task.bounds)) {
                foreground(request, focused.invoke(service), taskId, homeId, user, false);
                resize.invoke(service, taskId, target, 0);
            }
            if (wasFullscreen) {
                foreground(request, focused.invoke(service), taskId, homeId, user, false);
                focus.invoke(service, homeId);
            }
            foreground(request, focused.invoke(service), taskId, homeId, user, false);
            focus.invoke(service, taskId);
            // setFocusedTask is void: a rejected or racing focus must not return RESUMED_NATIVE
            // while HOME remains foreground. Re-read the focused stack and require the map task.
            requireFocusedTask(focused.invoke(service), taskId, user);
        }
        boolean geometry = false;
        for (int attempt = 0; attempt < 8; attempt++) {
            task = awaitMap(request, service, stacks, pkg, user, taskId);
            request.taskEvidence = request.taskEvidence.split(" afterTask=", 2)[0] + task.evidence("after");
            geometry = departure ? fullscreenGeometry(task) : task.mode == 5 && target.equals(task.bounds);
            if (geometry) break;
            Thread.sleep(40L);
        }
        if (!geometry) throw new IllegalStateException("GEOMETRY_NOT_VERIFIED");
        String bounds = rectangle(task.bounds);
        return "OK code=" + (departure ? "BACKGROUND_FULLSCREEN" : "RESUMED_NATIVE")
                + " user=" + user + " package=" + pkg + " task=" + taskId + " stack=" + task.stack
                + " component=" + task.component
                + " display=0 windowingMode=" + task.mode + " bounds=" + bounds
                + " launched=0 method=N2 phase=peer-surface visible=" + task.visibility() + " drawn=unknown"
                + " geometry=" + (departure ? "fullscreen" : "compact") + " overrideBounds=unknown provenance=ATM_STACK"
                + request.taskEvidence + request.foregroundEvidence;
    }

    private static Task awaitMap(Request request, Object service, Method stacks, String pkg, int user, int id) throws Exception {
        for (int attempt = 0; attempt < 8; attempt++) {
            request.current();
            Task task = resolve(stacks.invoke(service), pkg, user, id);
            if (task != null) {
                request.taskEvidence = request.taskEvidence.split(" afterTask=", 2)[0] + task.evidence("after");
                if (task.foreignTop || !"unknown".equals(task.component)) { requireMap(task); return task; }
            }
            Thread.sleep(40L);
        }
        throw new IllegalStateException("TASK_OBSERVATION_UNCERTAIN");
    }

    // Runs only behind main's API29/root gate, including calls from the persistent broker.
    // Keep the intentional hidden display read scoped here; reflection failures stay UNKNOWN.
    @SuppressLint({"BlockedPrivateApi", "PrivateApi"})
    private static boolean fullscreenGeometry(Task task) throws Exception {
        if (task == null || task.mode != 1 || task.bounds == null || task.bounds.isEmpty()) return false;
        // API29 taskBounds are effective inherited bounds. Requested override bounds are not
        // exposed by StackInfo. Compare against the independently observed logical display.
        Object global = Class.forName("android.hardware.display.DisplayManagerGlobal").getMethod("getInstance").invoke(null);
        Object info = global.getClass().getMethod("getDisplayInfo", int.class).invoke(global, task.display);
        if (info == null) return false;
        int width = info.getClass().getField("logicalWidth").getInt(info);
        int height = info.getClass().getField("logicalHeight").getInt(info);
        return width > 0 && height > 0 && task.bounds.left == 0 && task.bounds.top == 0
                && task.bounds.right == width && task.bounds.bottom == height;
    }

    private static void requireFullscreenGeometry(Task task) throws Exception {
        if (!fullscreenGeometry(task)) throw new IllegalStateException("GEOMETRY_NOT_VERIFIED");
    }

    private static String rectangle(Rect bounds) {
        return bounds == null ? "unknown" : bounds.left + "," + bounds.top + "," + bounds.right + "," + bounds.bottom;
    }

    private static void requireFocusedTask(Object verified, int taskId, int user) throws ReflectiveOperationException {
        if (verified == null || verified.getClass().getField("displayId").getInt(verified) != 0)
            throw new IllegalStateException("FOREGROUND_CHANGED");
        int[] focusedIds = (int[]) verified.getClass().getField("taskIds").get(verified);
        int[] focusedUsers = (int[]) verified.getClass().getField("taskUserIds").get(verified);
        if (focusedIds == null || focusedUsers == null || focusedIds.length != 1
                || focusedUsers.length != 1 || focusedUsers[0] != user || focusedIds[0] != taskId)
            throw new IllegalStateException("FOREGROUND_CHANGED");
    }

    private static void requireHiddenSplash(Task task, int stack, Rect target) {
        requireParkable(task);
        if (stack < 0 || task.stack != stack || task.mode != 5 || task.visible != 0 || !target.equals(task.bounds)
                || !NavigationTaskStage.isSplash(task.baseComponent) || !NavigationTaskStage.isSplash(task.component))
            throw new IllegalStateException("TASK_AUTHORITY_CHANGED");
    }

    private static void requireMap(Task task) {
        requireParkable(task);
        String stage = mapStage(task.component);
        if (!"MAP".equals(stage)) throw new IllegalStateException(stage);
    }

    static String mapStage(String component) { return NavigationTaskStage.of(component); }
    private static void requireParkable(Task task) {
        if (task == null) throw new IllegalStateException("TASK_NOT_FOUND");
        if (task.foreignTop) throw new IllegalStateException("LEGITIMATE_FOREIGN_ACTIVITY");
        if ("unknown".equals(task.component)) throw new IllegalStateException("TASK_OBSERVATION_UNCERTAIN");
        if (task.taskCount != 1 || task.display != 0 || task.activityType != 1
                || task.mode != 1 && task.mode != 5) throw new IllegalStateException("TASK_AUTHORITY_CHANGED");
    }
    private static void requireHome(Task home) {
        if (home == null || home.display != 0 || home.mode != 1 || home.taskCount != 1
                || !homeComponent(home.component)) throw new IllegalStateException("HOME_STATE_CHANGED");
    }
    private static boolean homeComponent(String component) {
        return "com.cbkii.ts18launcher/com.cbkii.ts18launcher.HomeAlias".equals(component)
                || "com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity".equals(component);
    }

    private static void foreground(Request request, Object focused, int task, int home, int user, boolean departure) throws Exception {
        request.current();
        if (focused == null || focused.getClass().getField("displayId").getInt(focused) != 0)
            throw new IllegalStateException("FOREGROUND_CHANGED");
        int[] ids = (int[]) focused.getClass().getField("taskIds").get(focused);
        int[] users = (int[]) focused.getClass().getField("taskUserIds").get(focused);
        ComponentName top = (ComponentName) focused.getClass().getField("topActivity").get(focused);
        request.foregroundEvidence = " foregroundTasks=" + java.util.Arrays.toString(ids).replace(" ", "")
                + " foregroundUsers=" + java.util.Arrays.toString(users).replace(" ", "")
                + " foregroundTop=" + (top == null ? "unknown" : top.flattenToString());
        if (ids == null || users == null || ids.length != 1 || users.length != 1 || users[0] != user || top == null
                || (departure ? ids[0] == task || ids[0] == home : ids[0] != task && ids[0] != home))
            throw new IllegalStateException("FOREGROUND_CHANGED");
        String activity = top.flattenToString();
        // No cached ownership: every privileged mutation re-reads the focused window. A racing
        // focus change inside a request is exactly when verification must not be skipped.
        // Display focus and window ownership are distinct OEM dump surfaces.
        // Correlate the exact focused token before/after the bounded owner read.
        long focusAt = android.os.SystemClock.elapsedRealtime();
        String displays = windowDump("displays", request);
        String focusedWindow = StartupMaskFocus.focusedWindow(displays);
        if (focusedWindow.isEmpty()) throw focusUnknown("FOCUS_MISSING");
        String owners = !request.maskTitle.isEmpty() && focusedWindow.endsWith(" " + request.maskTitle + "}")
                ? windowDump("windows", request) : "";
        String latest = windowDump("displays", request);
        if (!focusedWindow.equals(StartupMaskFocus.focusedWindow(latest)))
            throw focusUnknown("WINDOW_TOKEN_MISMATCH");
        if (android.os.SystemClock.elapsedRealtime() - focusAt > 2000L)
            throw focusUnknown("FOCUS_STALE");
        request.current();
        if (!owners.isEmpty()) {
            if (StartupMaskFocus.ownsFocusedWindow(displays, owners, request.maskTitle, user)) return;
            throw focusUnknown("MASK_OWNER_MISMATCH");
        }
        java.util.regex.Matcher matcher = FOCUSED_COMPONENT.matcher(focusedWindow);
        if (!matcher.matches() || Integer.parseInt(matcher.group(1)) != user)
            throw new IllegalStateException("STARTUP_FOCUS_UNKNOWN");
        ComponentName window = ComponentName.unflattenFromString(matcher.group(2));
        String component = window == null ? "" : window.flattenToString();
        if (!(component.equals(activity) || homeComponent(component) && homeComponent(activity)))
            throw new IllegalStateException("FOREGROUND_CHANGED");
        request.current();
    }

    private static IllegalStateException focusUnknown(String reason) {
        android.util.Log.i("TS18Nav", "focus unavailable reason=" + reason);
        return new IllegalStateException("STARTUP_FOCUS_UNKNOWN");
    }

    private static String windowDump(String scope, Request request) throws Exception {
        request.current();
        long started = android.os.SystemClock.elapsedRealtime();
        try {
            String text = NavWindowProbe.read(new ProcessBuilder("/system/bin/dumpsys", "window", scope),
                    Math.min(1200L, request.deadline - started - 50L));
            request.current();
            return text;
        } catch (NavWindowProbe.Failure unavailable) {
            android.util.Log.i("TS18Nav", "focus probe scope=" + scope + " reason=" + unavailable.reason
                    + " elapsedMs=" + (android.os.SystemClock.elapsedRealtime() - started)
                    + " " + unavailable.getMessage());
            throw focusUnknown(unavailable.reason);
        }
    }

    /**
     * A task whose Activities finished (Back on Android 10, or an app finish) leaves Recents with
     * stackId=-1 and numActivities=0 while its process can stay alive. Recents resumes that
     * SAME task ID through startActivityFromRecents; an ordinary launcher intent instead creates a
     * new task. Read-only recent-task reports the unique retained candidate;
     * reacquire-recent resumes only the caller-named one and reads back that exact ID.
     * Any live, running or unaccounted package task is contrary evidence and is never resumed.
     */
    // Root app_process only (main's API29/UID0 gate); hidden ATM/Recents contracts stay UNKNOWN.
    @SuppressLint({"BlockedPrivateApi", "PrivateApi"})
    private static void retainedRecent(String action, String[] args, Object service, Class<?> api,
                                       Method stacks, String pkg, int user, int hint) throws Exception {
        boolean start = "reacquire-recent".equals(action);
        if (start && (hint <= 0 || args.length != 5)) throw new IllegalArgumentException("TASK_AUTHORITY_REQUIRED");
        int mode = start ? Integer.parseInt(args[4]) : 0;
        if (start && mode != 1 && mode != 5) throw new IllegalArgumentException("BAD_MODE");
        Task live = resolve(stacks.invoke(service), pkg, user, 0);
        if (live != null) { System.out.println(live.record()); return; }
        Object slice = api.getMethod("getRecentTasks", int.class, int.class, int.class)
                .invoke(service, 32, 0x0002 /* RECENT_IGNORE_UNAVAILABLE */, user);
        Object listed = slice == null ? null : slice.getClass().getMethod("getList").invoke(slice);
        if (!(listed instanceof List)) throw new IllegalStateException("RECENTS_UNREADABLE");
        int candidate = -1, retained = 0;
        for (Object info : (List<?>) listed) {
            Class<?> type = info.getClass();
            Object base = type.getField("baseIntent").get(info);
            ComponentName component = base instanceof android.content.Intent
                    ? ((android.content.Intent) base).getComponent() : null;
            if (type.getField("userId").getInt(info) != user) continue;
            if (component == null) throw new IllegalStateException("RECENT_IDENTITY_UNREADABLE");
            if (!pkg.equals(component.getPackageName())) continue;
            int id = type.getField("taskId").getInt(info);
            if (type.getField("stackId").getInt(info) != -1 || type.getField("isRunning").getBoolean(info)
                    || type.getField("numActivities").getInt(info) != 0)
                throw new IllegalStateException("TASK_OBSERVATION_UNCERTAIN");
            retained++;
            if (hint <= 0 || id == hint) candidate = id;
        }
        if (hint <= 0 && retained > 1) throw new IllegalStateException("TASK_AMBIGUOUS");
        if (candidate <= 0) { System.out.println("NONE"); return; }
        if (!start) { System.out.println("RECENT " + candidate); return; }
        // Re-read the live owner after Recents discovery. A newly live task is reused, never started.
        Task appeared = resolve(stacks.invoke(service), pkg, user, 0);
        if (appeared != null) { System.out.println(appeared.record()); return; }
        try {
            requireRecentHome(service, api, stacks, user, candidate);
        } catch (Exception unavailable) {
            // No start has been attempted; the shell may restore its prior claim exactly.
            System.out.println("REFUSED FOREGROUND_NOT_VERIFIED");
            System.exit(5);
            return;
        }
        android.app.ActivityOptions options = android.app.ActivityOptions.makeBasic();
        options.setLaunchDisplayId(0);
        android.app.ActivityOptions.class.getMethod("setLaunchWindowingMode", int.class).invoke(options, mode);
        int code;
        try {
            code = (Integer) api.getMethod("startActivityFromRecents", int.class, android.os.Bundle.class)
                    .invoke(service, candidate, options.toBundle());
        } catch (InvocationTargetException refused) {
            Throwable cause = refused.getTargetException();
            // Framework argument and permission checks precede any Activity start.
            if (cause instanceof SecurityException || cause instanceof IllegalArgumentException) {
                System.out.println("REFUSED " + cause.getClass().getSimpleName());
                System.exit(5);
            }
            throw refused;
        }
        if (code < 0) { System.out.println("REFUSED start=" + code); System.exit(5); }
        for (int attempt = 0; attempt < 12; attempt++) {
            Task resumed = resolve(stacks.invoke(service), pkg, user, candidate);
            if (resumed != null) { System.out.println(resumed.record()); return; }
            Thread.sleep(50L);
        }
        throw new IllegalStateException("REACQUIRE_UNCONFIRMED");
    }

    /** Same live HOME/task/window proof as broker mutations, immediately before Recents start. */
    private static void requireRecentHome(Object service, Class<?> api, Method stacks,
                                          int user, int candidate) throws Exception {
        Object focused = api.getMethod("getFocusedStackInfo").invoke(service);
        if (focused == null) throw new IllegalStateException("FOREGROUND_CHANGED");
        int[] ids = (int[]) focused.getClass().getField("taskIds").get(focused);
        if (ids == null || ids.length != 1 || ids[0] <= 0)
            throw new IllegalStateException("FOREGROUND_CHANGED");
        int home = ids[0];
        requireHome(resolve(stacks.invoke(service), "com.cbkii.ts18launcher", user, home));
        Request proof = new Request(new String[] { "REQUEST", "1",
                String.valueOf(android.os.SystemClock.elapsedRealtime() + 4500L),
                String.valueOf(EPOCH.get()), "recent" });
        foreground(proof, api.getMethod("getFocusedStackInfo").invoke(service),
                candidate, home, user, false);
        proof.current();
    }

    private static Task resolve(Object raw, String pkg, int user, int hint) throws Exception {
        if (!(raw instanceof List)) throw new IllegalStateException("STACKS_UNREADABLE");
        Task found = null;
        for (Object stack : (List<?>) raw) {
            Class<?> type = stack.getClass();
            int[] ids = (int[]) type.getField("taskIds").get(stack);
            String[] names = (String[]) type.getField("taskNames").get(stack);
            int[] users = (int[]) type.getField("taskUserIds").get(stack);
            Rect[] bounds = (Rect[]) type.getField("taskBounds").get(stack);
            Configuration config = (Configuration) type.getField("configuration").get(stack);
            Object window = Configuration.class.getField("windowConfiguration").get(config);
            int mode = (Integer) window.getClass().getMethod("getWindowingMode").invoke(window);
            int activityType = (Integer) window.getClass().getMethod("getActivityType").invoke(window);
            if (ids == null || names == null || users == null || ids.length != names.length
                    || ids.length != users.length) throw new IllegalStateException("STACKS_INCOMPLETE");
            for (int i = 0; i < ids.length; i++) {
                // Stack taskNames describe the base/original component, not immutable top Activity.
                ComponentName component = ComponentName.unflattenFromString(names[i] == null ? "" : names[i]);
                if (users[i] != user || (hint > 0 && ids[i] != hint)) continue;
                if (component == null) throw new IllegalStateException("TASK_NAME_UNREADABLE");
                if (!pkg.equals(component.getPackageName())) continue;
                if (found != null) throw new IllegalStateException("TASK_AMBIGUOUS");
                found = new Task();
                found.id = ids[i]; found.stack = type.getField("stackId").getInt(stack);
                found.display = type.getField("displayId").getInt(stack);
                found.mode = mode; found.activityType = activityType; found.taskCount = ids.length;
                found.component = component.flattenToString();
                found.baseComponent = found.component;
                ComponentName top = (ComponentName) type.getField("topActivity").get(stack);
                found.foreignTop = top != null && !pkg.equals(top.getPackageName());
                // The stack top is the task top only for an exclusive stack. Preserve base
                // ownership separately; never mistake the launch alias for bootstrap readiness.
                found.component = ids.length == 1 && top != null ? top.flattenToString() : "unknown";
                found.bounds = bounds != null && i < bounds.length ? bounds[i] : null;
                // ActivityManager.StackInfo.visible (hidden, API 29): whether the stack should be
                // visible now. Absent or unreadable stays unknown and never fails the request.
                try { found.visible = type.getField("visible").getBoolean(stack) ? 1 : 0; }
                catch (ReflectiveOperationException | RuntimeException unknown) { found.visible = -1; }
            }
        }
        return found;
    }

    private static final class Task {
        int id, stack, display, mode, activityType, taskCount;
        String component, baseComponent;
        boolean foreignTop;
        int visible = -1;
        Rect bounds;
        String evidence(String phase) {
            return " " + phase + "Task=" + id + " " + phase + "Stack=" + stack + " " + phase + "Display=" + display
                    + " " + phase + "Mode=" + mode + " " + phase + "Bounds=" + rectangle(bounds)
                    + " " + phase + "Base=" + baseComponent + " " + phase + "Top=" + component;
        }
        String visibility() { return visible < 0 ? "unknown" : Integer.toString(visible); }
        String record() {
            String rectangle = bounds == null ? "unknown"
                    : bounds.left + "," + bounds.top + "," + bounds.right + "," + bounds.bottom;
            return "FOUND " + id + " " + stack + " " + display + " " + mode + " "
                    + rectangle + " " + component + " unknown";
        }
    }
}
