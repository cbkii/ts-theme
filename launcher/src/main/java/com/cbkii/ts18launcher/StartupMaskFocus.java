package com.cbkii.ts18launcher;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** One process-owned mask capability, carried only on the existing private root pipes. */
final class StartupMaskFocus {
    static volatile String activeTitle = "";

    private static final String FOCUS = "mCurrentFocus=";
    private static final Pattern TITLE = Pattern.compile("TS18Ready_[0-9]{5,9}_[a-f0-9]{32}");
    private static final Pattern OVERLAY = Pattern.compile("ty=(?:2038|APPLICATION_OVERLAY)(?:\\s|[}])");

    static boolean validTitle(String title) {
        return title != null && !title.isEmpty() && TITLE.matcher(title).matches();
    }

    static boolean ownsFocusedWindow(String dump, String title, int user) {
        return ownsFocusedWindow(dump, dump, title, user);
    }

    static String focusedWindow(String displays) {
        if (displays == null || displays.length() > 524288) return "";
        int first = displays.indexOf(FOCUS);
        // A second, even truncated, field means the display evidence is ambiguous.
        if (first < 0 || displays.indexOf(FOCUS, first + FOCUS.length()) >= 0) return "";
        int start = first + FOCUS.length(), end = start;
        while (end < displays.length() && displays.charAt(end) != '\r' && displays.charAt(end) != '\n') end++;
        String window = displays.substring(start, end).trim();
        if (window.endsWith(":")) window = window.substring(0, window.length() - 1).trim();
        return window.startsWith("Window{") && window.endsWith("}") ? window : "";
    }

    static boolean ownsFocusedWindow(String displays, String windows, String title, int user) {
        if (!validTitle(title) || windows == null || windows.isEmpty() || windows.length() > 524288) return false;
        int uid;
        try { uid = Integer.parseInt(title.split("_")[1]); }
        catch (RuntimeException invalid) { return false; }
        if (uid / 100000 != user || uid % 100000 < 10000) return false;
        // Focus and owner data have separate authorities. Never let a display's copy of a
        // window block supply missing owner data or a repeated focus in windows select the token.
        String window = focusedWindow(displays);
        if (!window.matches("Window\\{[a-fA-F0-9]+ u" + user + " " + Pattern.quote(title) + "\\}")) return false;
        Matcher block = Pattern.compile("(?ms)^\\s*Window #\\d+ " + Pattern.quote(window)
                + ":?(.*?)(?=^\\s*Window #|\\z)").matcher(windows);
        if (!block.find()) return false;
        int start = block.start(1), end = block.end(1);
        return !block.find()
                && Pattern.compile("mOwnerUid=" + uid + "(?:\\s|$)").matcher(windows).region(start, end).find()
                && OVERLAY.matcher(windows).region(start, end).find();
    }
}
