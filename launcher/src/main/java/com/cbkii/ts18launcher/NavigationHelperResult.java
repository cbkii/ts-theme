package com.cbkii.ts18launcher;

import java.util.HashMap;
import java.util.Map;

/** Bounded parser for machine-readable navigation-task helper responses. */
final class NavigationHelperResult {
    final boolean success; final String code; final int userId; final int taskId; final int stackId;
    final int displayId; final int windowingMode; final int supportsPip;
    final int launched; final int transactionId;
    final int helpExit; final int helpWindowingMode; final int helpDisplay; final int launchExit;
    final int windowVisible; final int windowDrawn; final String phase; final String method; final String geometry;
    final String packageName; final String component; final String bounds; final String pinnedPackage; final String raw;

    private NavigationHelperResult(boolean success, String code, int userId, int taskId, int stackId,
            int displayId, int windowingMode, int supportsPip, int launched, int transactionId,
            int helpExit, int helpWindowingMode, int helpDisplay, int launchExit,
            String packageName,
            String component, String bounds, String pinnedPackage, String raw, int windowVisible, int windowDrawn, String phase) {
        String protocol = lastProtocolLine(raw);
        String parsedMethod = "";
        String parsedGeometry = "";
        for (String token : protocol.split("\\s+")) {
            if (token.equals("method=N1")) parsedMethod = "N1";
            else if (token.equals("method=N2")) parsedMethod = "N2";
            if (token.equals("geometry=fullscreen")) parsedGeometry = "fullscreen";
        }
        this.method = parsedMethod;
        this.geometry = parsedGeometry;
        this.windowVisible=windowVisible; this.windowDrawn=windowDrawn; this.phase=phase;
        this.success=success; this.code=code; this.userId=userId; this.taskId=taskId; this.stackId=stackId;
        this.displayId=displayId; this.windowingMode=windowingMode; this.supportsPip=supportsPip;
        this.launched=launched; this.transactionId=transactionId;
        this.helpExit=helpExit; this.helpWindowingMode=helpWindowingMode;
        this.helpDisplay=helpDisplay; this.launchExit=launchExit;
        this.packageName=packageName; this.component=component; this.bounds=bounds;
        this.pinnedPackage=pinnedPackage; this.raw=raw;
    }
    static NavigationHelperResult parse(String output) {
        String raw=output==null?"":output.trim(); String line=lastProtocolLine(raw);
        if(line.isEmpty()) return failure(raw.isEmpty()?"NO_RESPONSE":"BAD_RESPONSE", raw);
        String[] pieces=line.split("\\s+"); boolean ok="OK".equals(pieces[0]); boolean fail="FAIL".equals(pieces[0]);
        if(!ok&&!fail) return failure("BAD_RESPONSE",raw);
        Map<String,String> values=new HashMap<>();
        for(int i=1;i<pieces.length;i++){ int eq=pieces[i].indexOf('='); if(eq>0) values.put(pieces[i].substring(0,eq),pieces[i].substring(eq+1)); }
        String code=values.containsKey("code")?values.get("code"):(ok?"OK":"UNKNOWN");
        return new NavigationHelperResult(ok,code,parseNonNegative(values.get("user")),parseNonNegative(values.get("task")),parseNonNegative(values.get("stack")),
                parseNonNegative(values.get("display")),parseNonNegative(values.get("windowingMode")),parseTriState(values.get("supportsPip")),
                parseTriState(values.get("launched")),parseNonNegative(values.get("transaction")),
                parseNonNegative(values.get("helpExit")),parseTriState(values.get("helpWindowingMode")),
                parseTriState(values.get("helpDisplay")),parseNonNegative(values.get("launchExit")),
                safe(values.get("package")),safe(values.get("component")),safe(values.get("bounds")),safe(values.get("pinnedPackage")),raw,parseTriState(values.get("visible")),parseTriState(values.get("drawn")),safe(values.get("phase")));
    }
    static NavigationHelperResult failure(String code,String raw){ return new NavigationHelperResult(false,code,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,"","","","",raw==null?"":raw,-1,-1,""); }
    static NavigationHelperResult withCode(NavigationHelperResult source, String code, String rawSuffix) {
        if (source == null) return failure(code, rawSuffix);
        String raw = source.raw == null ? "" : source.raw;
        if (rawSuffix != null && !rawSuffix.isEmpty()) raw = raw + "\n" + rawSuffix;
        // Retain the last observed identity as diagnostic authority, but an uncertainty result is
        // never a fresh successful verification and must not pass success-gated controller checks.
        return new NavigationHelperResult(false, code, source.userId, source.taskId,
                source.stackId, source.displayId, source.windowingMode, source.supportsPip,
                source.launched, source.transactionId, source.helpExit, source.helpWindowingMode,
                source.helpDisplay, source.launchExit, source.packageName, source.component,
                source.bounds, source.pinnedPackage, raw, source.windowVisible, source.windowDrawn, source.phase);
    }
    boolean repairableGeometry() {
        return !success && ("WINDOWING_MODE_MISMATCH".equals(code) || "BOUNDS_MISMATCH".equals(code));
    }

    boolean presentationConfirmed() { return success && windowVisible == 1 && windowDrawn == 1; }
    boolean fullscreenGeometryConfirmed() {
        if (!success || displayId != 0 || windowingMode != 1 || !"fullscreen".equals(geometry)) return false;
        String[] sides = bounds.split(",");
        if (sides.length != 4) return false;
        return "0".equals(sides[0]) && "0".equals(sides[1])
                && parseNonNegative(sides[2]) > 0 && parseNonNegative(sides[3]) > 0;
    }
    private static String lastProtocolLine(String raw){
        if(raw==null||raw.isEmpty()) return ""; String[] lines=raw.split("\\r?\\n");
        for(int i=lines.length-1;i>=0;i--){ String line=lines[i].trim(); if(line.startsWith("OK ")||line.equals("OK")||line.startsWith("FAIL ")||line.equals("FAIL")) return line; }
        return "";
    }
    private static int parseNonNegative(String value){ if(value==null||"unknown".equals(value)) return -1; try{int parsed=Integer.parseInt(value);return parsed>=0?parsed:-1;}catch(NumberFormatException ignored){return -1;} }
    private static int parseTriState(String value){ if("1".equals(value)||"true".equals(value))return 1; if("0".equals(value)||"false".equals(value))return 0; return -1; }
    private static String safe(String value){return value==null?"":value;}
}
