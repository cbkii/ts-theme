#!/usr/bin/env python3
"""Read-only startup-authority timeline for TS18 physical-validation logcat captures.

Input: a reassembled v3.x ``.tar.gz``, an evidence directory holding ``boot-<n>-<id>/``
folders, or one or more plain ``target-logcat-*.txt`` / ``framework-admission-*.txt``
files captured with ``-v threadtime -v monotonic``. No device access; nothing is modified.

Parsed: launcher tags (TS18Startup, TS18Media, TS18Nav), the source app's TS18Browser
service phases, and only those MediaBrowser/MediaBrowserService/MBServiceCompat/ActivityManager lines that
describe a browser bind of the package the launcher tried to connect. Map, location,
account and notification content is never copied into the report. Every derived
value is an OBSERVATION from log lines; the ``inference`` fields are labelled
interpretations, not verdicts, and none of them is a functional PASS.

Clocks: TS18Startup ``elapsed=`` and TS18Media ``<n>ms`` are elapsedRealtime. Logcat's
monotonic column excludes suspend. Durations between helper/controller lines use the
monotonic column; the reported ``clock_offset_ms`` range shows whether the two clocks
diverged (for example after ACC sleep) inside one boot.
"""
from __future__ import annotations

import argparse
import json
import re
import tarfile
from pathlib import Path, PurePosixPath
from typing import Iterable, Iterator

MAX_LOG_BYTES = 64 * 1024 * 1024
CONSENT_WINDOW_MS = 8000  # CompactStartupClient snapshot lifetime (sampledAt + 8000)
TAGS = {"TS18Startup", "TS18Media", "TS18Nav", "TS18Browser", "MediaBrowser", "MediaBrowserService",
        "MBServiceCompat"}
# ActivityManager is high-volume; keep only bind/admission lines, matched to a package later.
AM_KEEP = ("Start proc ", "Background start not allowed", "Unable to start service", "Process ")
BIND_WINDOW_MS = 30000
SERVER_TAGS = ("TS18Browser", "MediaBrowserService", "MBServiceCompat")
LAUNCHER = "com.cbkii.ts18launcher"
LINE = re.compile(r"^\s*(\d+)\.(\d+)\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(\S+?)\s*:\s(.*)$")
RUN_DIR = re.compile(r"boot-([123])-([0-9a-f-]{8,64})")
LOG_FILE = re.compile(r"(target-logcat|framework-admission)-(\d+)\.txt")
PHASE = re.compile(r"^phase=([a-z0-9._-]+) elapsed=(\d+) process=(-?\d+)(?: (.*))?$")
MEDIA = re.compile(r"^(\d+)ms ([^/ ]+)/(\S+)(?: · (.*?))?(?: uid=\d+)?$")
KV = re.compile(r"([A-Za-z_]+)=(\S+)")


def safe_parts(name: str) -> list[str]:
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("..", "") for part in path.parts):
        raise ValueError(f"Unsafe archive entry: {name}")
    return list(path.parts)


def run_key(parts: Iterable[str]) -> str:
    for part in parts:
        if RUN_DIR.fullmatch(part):
            return part
    return "unscoped"


def order(match: re.Match) -> tuple[str, int]:
    return match.group(1), int(match.group(2))


def iter_logs(paths: list[Path]) -> Iterator[tuple[str, tuple[str, int], bytes]]:
    """Yield (run, file-order, bytes) for every captured logcat file, bounded per file."""
    for path in paths:
        if path.is_file() and LOG_FILE.fullmatch(path.name):
            yield run_key(path.resolve().parts), order(LOG_FILE.fullmatch(path.name)), _read(path)
        elif path.is_dir():
            for file in sorted(path.rglob("*.txt")):
                match = LOG_FILE.fullmatch(file.name)
                if match and file.is_file() and not file.is_symlink():
                    yield run_key(file.relative_to(path).parts), order(match), _read(file)
        elif path.is_file():
            with tarfile.open(path, "r:*") as tar:
                for member in tar:
                    parts = safe_parts(member.name)
                    match = LOG_FILE.fullmatch(parts[-1]) if parts else None
                    if not match or not member.isfile() or member.issym() or member.islnk():
                        continue
                    handle = tar.extractfile(member)
                    if handle is not None:
                        yield run_key(parts), order(match), handle.read(MAX_LOG_BYTES)
        else:
            raise FileNotFoundError(path)


def _read(path: Path) -> bytes:
    with path.open("rb") as handle:
        return handle.read(MAX_LOG_BYTES)


def parse_lines(blobs: list[bytes]) -> list[dict]:
    """Parse launcher-tag lines; identical lines from logcat restarts are kept once."""
    seen, events = set(), []
    for blob in blobs:
        for raw in blob.decode("utf-8", "replace").splitlines():
            match = LINE.match(raw)
            if not match:
                continue
            tag, msg = match.group(6), match.group(7)
            if tag not in TAGS and not (tag == "ActivityManager" and msg.startswith(AM_KEEP)):
                continue
            key = raw.strip()
            if key in seen:
                continue
            seen.add(key)
            millis = match.group(2)[:3].ljust(3, "0")
            events.append(dict(mono_ms=int(match.group(1)) * 1000 + int(millis), pid=int(match.group(3)),
                               level=match.group(5), tag=match.group(6), msg=match.group(7).rstrip()))
    events.sort(key=lambda e: e["mono_ms"])  # stable: equal timestamps keep file order
    return events


def kv(text: str) -> dict:
    return dict(KV.findall(text or ""))


def analyse_run(events: list[dict]) -> dict:
    phases, media, nav = {}, [], []
    offsets, boot_ids = [], set()
    for event in events:
        if event["tag"] == "TS18Startup":
            match = PHASE.match(event["msg"])
            if not match:
                continue
            name, elapsed = match.group(1), int(match.group(2))
            offsets.append(elapsed - event["mono_ms"])
            detail = kv(match.group(4))
            if "boot_id" in detail:
                boot_ids.add(detail["boot_id"])
            phases.setdefault(name, dict(elapsed_ms=elapsed, process_ms=int(match.group(3)),
                                         detail={k: v for k, v in detail.items() if k != "boot_id"}))
        elif event["tag"] == "TS18Media":
            match = MEDIA.match(event["msg"])
            if match:
                offsets.append(int(match.group(1)) - event["mono_ms"])
                media.append(dict(elapsed_ms=int(match.group(1)), mono_ms=event["mono_ms"], surface=match.group(2),
                                  event=match.group(3), detail=kv(match.group(4)), text=match.group(4) or ""))
        elif event["tag"] == "TS18Nav":
            nav.append(event)

    offset = (sorted(offsets)[len(offsets) // 2]) if offsets else 0

    def as_elapsed(mono: int) -> int:
        return mono + offset

    operations, launches, windowed, failures = [], [], [], []
    for event in nav:
        msg, at = event["msg"], event["mono_ms"]
        if msg.startswith("operation start "):
            d = kv(msg)
            operations.append(dict(mono_ms=at, transaction=d.get("transaction"), method=d.get("method"),
                                   goal=d.get("goal")))
        elif msg.startswith("cold launch "):
            d = kv(msg)
            launches.append(dict(mono_ms=at, transaction=d.get("transaction"), mode=d.get("mode")))
        elif msg.startswith("windowed "):
            d = kv(msg)
            windowed.append(dict(mono_ms=at, transaction=d.get("transaction"), mode=d.get("mode"),
                                 launched=d.get("launched")))
        elif msg.startswith("FAIL "):
            failures.append(dict(mono_ms=at, source="helper", code=msg.split()[1] if len(msg.split()) > 1 else "?"))
        elif msg.startswith("native navigation failed "):
            failures.append(dict(mono_ms=at, source="controller-latch", code=kv(msg).get("detail", "?")))
        elif msg.startswith("focus reason="):
            failures.append(dict(mono_ms=at, source="helper-focus", code=kv(msg).get("reason", "?")))

    # Fullscreen-first phase: helper cold launch in mode 1 until the matching windowed result.
    fullscreen = []
    for launch in launches:
        done = next((w for w in windowed if w["transaction"] == launch["transaction"]
                     and w["mono_ms"] >= launch["mono_ms"]), None)
        fullscreen.append(dict(transaction=launch["transaction"], cold_mode=launch["mode"],
                               windowed_mode=done["mode"] if done else None,
                               fullscreen_phase_ms=(done["mono_ms"] - launch["mono_ms"]) if done else None))

    # Consent age at each cold launch: the latest accepted ON sample before it.
    accepted = [m for m in media if m["surface"] == "compact-startup" and m["event"] == "accepted-evidence"]
    consent = []
    for launch in launches:
        launch_elapsed = as_elapsed(launch["mono_ms"])
        prior = [m for m in accepted if m["elapsed_ms"] <= launch_elapsed]
        last_on = next((m for m in reversed(prior) if m["detail"].get("consent") == "ON"), None)
        sampled = int(last_on["detail"]["sampledAt"]) if last_on and last_on["detail"].get("sampledAt", "").isdigit() else None
        age = launch_elapsed - sampled if sampled is not None else None
        consent.append(dict(transaction=launch["transaction"], consent_age_ms=age,
                            within_window=None if age is None else 0 <= age <= CONSENT_WINDOW_MS,
                            latest_consent=prior[-1]["detail"].get("consent") if prior else None))

    yields = [dict(elapsed_ms=m["elapsed_ms"], event=m["event"], cause=m["detail"].get("cause"),
                   affects_cold_start=m["detail"].get("affectsColdStart"))
              for m in media if m["surface"] == "navigation" and m["event"] in ("automatic-cold-yield",
                                                                                  "automatic-cold-rearm")]
    consent_values = sorted({m["detail"].get("consent", "?") for m in accepted})
    first_input = phases.get("home.first_input", {}).get("elapsed_ms")
    first_launch = as_elapsed(launches[0]["mono_ms"]) if launches else None
    inference = []
    if not launches and first_input is not None and "ON" in consent_values:
        inference.append("No helper cold launch although consent=ON was observed and HOME input occurred; "
                         "consistent with the HOME-input automatic yield (finding A). Confirm with "
                         "automatic-cold-yield on builds that trace it."
                         + (" Helper/controller failures were also logged and are an alternative explanation."
                            if failures else ""))
    if launches and first_input is not None and first_input < first_launch:
        inference.append("HOME input preceded the first cold launch; the launch was therefore an explicit "
                         "or re-armed request, not the original automatic claim.")
    if any(f["cold_mode"] == "1" for f in fullscreen):
        inference.append("At least one cold launch was fullscreen-first (mode=1, N2 path); the yield-on-input "
                         "guard protects against this takeover.")
    if any(c["within_window"] is False for c in consent):
        inference.append("A cold launch occurred outside the 8 s consent window; check clock divergence "
                         "(clock_offset_ms) before treating this as a defect.")

    binds = browser_binds(media, [e for e in events if e["tag"] not in ("TS18Startup", "TS18Media", "TS18Nav")])
    for bind in binds:
        if bind["inference"]:
            inference.append(f"Browser attempt {bind['attempt']} ({bind['package']}): {bind['inference']}")

    return dict(
        boot_ids=sorted(boot_ids),
        clock_offset_ms=dict(min=min(offsets), median=offset, max=max(offsets)) if offsets else None,
        phases=phases,
        operations=operations,
        cold_launches=fullscreen,
        consent_at_launch=consent,
        consent_values_observed=consent_values,
        yields=yields,
        failures=failures,
        browser_binds=binds,
        first_launch_minus_first_input_ms=(first_launch - first_input)
        if first_input is not None and first_launch is not None else None,
        inference=inference,
    )


START_PROC = re.compile(r"^Start proc (\d+):([^/\s]+)/\S+ for (\S+)")


def classify_bind_line(event: dict, package: str) -> str | None:
    """Label one framework/server line for the attempted package; None when unrelated."""
    tag, msg = event["tag"], event["msg"]
    if tag == "TS18Browser":
        d = kv(msg)
        phase = d.get("phase")
        if phase == "create":
            return "server:create"
        if phase == "token":
            return f"server:token ready={d.get('ready')}"
        if phase == "bind":
            return f"server:bind binder={d.get('binder')} token={d.get('token')}"
        if phase == "root":
            return f"server:root token={d.get('token')}"
        return None
    # A framework MediaBrowser client on API29 reaches a MediaBrowserServiceCompat through its
    # framework MediaBrowserService delegate, which logs under "MediaBrowserService".
    if tag in ("MediaBrowserService", "MBServiceCompat"):
        if msg.startswith(f"No root for client {LAUNCHER} "):
            return "server:no-root"
        if msg.startswith("Calling onConnect() failed") and f"pkg={LAUNCHER}" in msg:
            return "server:onConnect-delivery-failed"
        return None
    if package not in msg:
        return None
    if tag == "ActivityManager":
        match = START_PROC.match(msg)
        if match and match.group(2).split(":")[0] == package:
            return f"framework:start-proc pid={match.group(1)} for={match.group(3)}"
        if msg.startswith("Background start not allowed"):
            return "framework:background-start-denied"
        if msg.startswith("Unable to start service"):
            return "framework:unable-to-start-service"
        if msg.startswith("Process ") and "has died" in msg:
            return "framework:process-died"
        return None
    if tag == "MediaBrowser":
        if msg.startswith("Failed binding to service"):
            return "client:bindService-threw"
        if msg.startswith("onConnectFailed for"):
            return "client:onConnectFailed"
        if msg.startswith("RemoteException during connect for"):
            return "client:connect-remote-exception"
        return None
    return None


def browser_binds(media: list[dict], lines: list[dict]) -> list[dict]:
    """Order each launcher browser connect attempt against framework and server evidence."""
    attempts = []
    for m in media:
        if m["surface"] != "m2" or m["event"] != "start-diagnostic" or not m["text"]:
            continue
        package, detail = m["text"].split()[0], kv(m["text"])
        if detail.get("phase") == "connect-request":
            attempts.append(dict(package=package, attempt=detail.get("attempt"), mono_ms=m["mono_ms"],
                                 outcome=None, steps=[]))
        elif "outcome" in detail:
            target = next((a for a in reversed(attempts) if a["package"] == package and a["outcome"] is None
                           and (detail.get("attempt") in (None, a["attempt"]))), None)
            if target is not None:
                target["outcome"] = dict(result=detail["outcome"], phase=detail.get("phase"),
                                         elapsed_ms=detail.get("elapsedMs"), at_ms=m["mono_ms"] - target["mono_ms"])
    for index, attempt in enumerate(attempts):
        begin = attempt["mono_ms"]
        end = begin + BIND_WINDOW_MS
        if index + 1 < len(attempts):
            end = min(end, attempts[index + 1]["mono_ms"])
        # Server-process lines (TS18Browser, MediaBrowserService, MBServiceCompat) do not name the
        # server package; when the package's process start is visible, attribute them by pid.
        pids = [int(m.group(1)) for line in lines if line["tag"] == "ActivityManager" and line["mono_ms"] < end
                for m in [START_PROC.match(line["msg"])] if m and m.group(2).split(":")[0] == attempt["package"]]
        attempt["server_pid"] = pids[-1] if pids else None
        for line in lines:
            if begin <= line["mono_ms"] < end:
                if line["tag"] in SERVER_TAGS and pids and line["pid"] != pids[-1]:
                    continue
                label = classify_bind_line(line, attempt["package"])
                if label:
                    attempt["steps"].append(dict(at_ms=line["mono_ms"] - begin, step=label))
        labels = [s["step"].split()[0] for s in attempt["steps"]]
        result = attempt["outcome"]["result"] if attempt["outcome"] else None
        note = ""
        # AOSP 10 MediaBrowser calls onConnectionFailed only when bindService returns false or
        # throws (before the server is involved), or when the service sends onConnectFailed,
        # which the framework MediaBrowserService does only for a null onGetRoot.
        if result == "failed":
            if "server:no-root" in labels or "client:onConnectFailed" in labels:
                note = ("the service refused the client: onGetRoot returned null (AOSP 10 sends "
                        "onConnectFailed only for a null root).")
            elif "client:bindService-threw" in labels:
                note = "bindService threw on the client before the service was involved."
            elif any(label.startswith("server:") for label in labels):
                note = ("server lines exist but no refusal was logged; AOSP 10 has no other failure "
                        "path after binding, so check capture completeness or attempt overlap.")
            else:
                note = ("no server or refusal evidence: consistent with bindService returning false "
                        "on the client (silent in AOSP 10), or with service lines that were not captured.")
        elif result is None:
            if "client:connect-remote-exception" in labels:
                note = "connect failed with a RemoteException; the framework reports this as a suspension."
            elif any(s["step"] == "server:root token=false" for s in attempt["steps"]):
                note = ("the root was requested before the session token existed; the framework service "
                        "sends no onConnect while its session is unset, so the client waits.")
            else:
                note = "no outcome logged for this attempt inside the capture."
        attempt["inference"] = note
    return attempts


def analyse(paths: list[Path]) -> dict:
    grouped: dict[str, list[tuple[tuple[str, int], bytes]]] = {}
    for run, order, blob in iter_logs(paths):
        grouped.setdefault(run, []).append((order, blob))
    runs = {}
    for run, blobs in sorted(grouped.items()):
        runs[run] = analyse_run(parse_lines([blob for _, blob in sorted(blobs, key=lambda item: item[0])]))
    return dict(schema="ts18-startup-authority-timeline/1", runs=runs,
                note="Observations from captured log lines only; not a functional or device qualification.")


def markdown(report: dict) -> str:
    out = ["# TS18 startup authority timeline", "", report["note"], ""]
    for run, r in report["runs"].items():
        out += [f"## {run}", "", f"- Boot IDs logged by launcher: {', '.join(r['boot_ids']) or 'none'}",
                f"- Clock offset elapsed−monotonic (ms): {r['clock_offset_ms']}",
                f"- Consent values observed: {', '.join(r['consent_values_observed']) or 'none'}",
                f"- First cold launch minus first HOME input (ms; negative = launch first): {r['first_launch_minus_first_input_ms']}", "",
                "| Phase | elapsed ms | since process ms | detail |", "|---|---|---|---|"]
        for name, p in sorted(r["phases"].items(), key=lambda item: item[1]["elapsed_ms"]):
            detail = " ".join(f"{k}={v}" for k, v in p["detail"].items())
            out.append(f"| `{name}` | {p['elapsed_ms']} | {p['process_ms']} | {detail} |")
        out += ["", "| Transaction | cold mode | windowed mode | fullscreen phase ms | consent age ms | in window |",
                "|---|---|---|---|---|---|"]
        for launch, consent in zip(r["cold_launches"], r["consent_at_launch"]):
            out.append(f"| {launch['transaction']} | {launch['cold_mode']} | {launch['windowed_mode']} | "
                       f"{launch['fullscreen_phase_ms']} | {consent['consent_age_ms']} | {consent['within_window']} |")
        if not r["cold_launches"]:
            out.append("| (no helper cold launch observed) | | | | | |")
        out.append("")
        for y in r["yields"]:
            out.append(f"- `{y['event']}` at {y['elapsed_ms']} ms cause={y['cause']} "
                       f"affectsColdStart={y['affects_cold_start']}")
        for bind in r["browser_binds"]:
            outcome = bind["outcome"] or {}
            out.append(f"- Browser connect `{bind['package']}` attempt {bind['attempt']}: "
                       f"outcome={outcome.get('result')} phase={outcome.get('phase')} "
                       f"elapsedMs={outcome.get('elapsed_ms')}")
            for step in bind["steps"]:
                out.append(f"  - +{step['at_ms']} ms {step['step']}")
        for f in r["failures"]:
            out.append(f"- Failure ({f['source']}) code `{f['code']}` at monotonic {f['mono_ms']} ms")
        for note in r["inference"]:
            out.append(f"- *Inference:* {note}")
        out.append("")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, default=Path("TS18-Startup-Authority-Timeline.md"))
    args = parser.parse_args()
    report = analyse(args.inputs)
    args.output.write_text(markdown(report), encoding="utf-8")
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Wrote {args.output} and {args.output.with_suffix('.json')}; runs={len(report['runs'])}")


if __name__ == "__main__":
    main()
