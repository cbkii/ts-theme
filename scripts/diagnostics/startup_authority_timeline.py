#!/usr/bin/env python3
"""Read-only startup-authority timeline for TS18 physical-validation logcat captures.

Input: a reassembled v3.x ``.tar.gz``, an evidence directory holding ``boot-<n>-<id>/``
or ``boot-followup-<uptime>-<id>/`` folders (or one such folder), or plain
``target-logcat-*.txt`` / ``framework-admission-*.txt`` files captured with
``-v threadtime -v monotonic``. No device access; nothing is modified.

Parsed: launcher tags (TS18Startup, TS18Media, TS18Nav), the source app's TS18Browser
service phases, and only those MediaBrowser/MediaBrowserService/MBServiceCompat/
ActivityManager lines that are attributable to a browser connect the launcher made.
The launcher's own startup-mask traces are paired into hold intervals and, where a follow-up
run has ``input-incident/`` dumps, compared with the TS18Ready_ mask windows those dumps
list (only the mask titles are read from them). Map, location, account and notification
content is never copied into the report.
Every derived value is an OBSERVATION from log lines; ``inference`` entries are
labelled interpretations, not verdicts, and none of them is a functional PASS.

Clocks: TS18Startup ``elapsed=`` and TS18Media ``<n>ms`` are elapsedRealtime. Logcat's
monotonic column excludes suspend. Durations between helper/controller lines use the
monotonic column; ``clock_offset_ms`` (elapsed − monotonic) shows whether the clocks
diverged inside one capture, for example after ACC sleep.
"""
from __future__ import annotations

import argparse
import json
import re
import tarfile
from pathlib import Path, PurePosixPath
from typing import Iterable, Iterator

MAX_LOG_BYTES = 64 * 1024 * 1024
CONSENT_WINDOW_MS = 8000  # CompactStartupClient: allowsAutomatic(now) == sampledAt <= now < sampledAt + 8000
CLOCK_DIVERGENCE_MS = 1000
BIND_WINDOW_MS = 30000
OUTCOME_SLACK_MS = 2000
LAUNCHER = "com.cbkii.ts18launcher"
BROWSER_ACTION = "android.media.browse.MediaBrowserService"  # framework SERVICE_INTERFACE
TAGS = {"TS18Startup", "TS18Media", "TS18Nav", "TS18Browser", "MediaBrowser", "MediaBrowserService",
        "MBServiceCompat"}
SERVER_TAGS = ("TS18Browser", "MediaBrowserService", "MBServiceCompat")
# ActivityManager is high-volume; keep only bind/admission lines, attributed to a package later.
AM_KEEP = ("Start proc ", "Background start not allowed", "Unable to start service", "Process ")
LINE = re.compile(r"^\s*(\d+)\.(\d+)\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(\S+?)\s*:\s(.*)$")
RUN_DIR = re.compile(r"boot-(?:\d+|followup-\d+)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
LOG_FILE = re.compile(r"(target-logcat|framework-admission)-(\d+)\.txt")
INCIDENT_FILE = re.compile(r"SAMPLES\.tsv|\d+-(?:input|windows)\.txt")
MAX_INCIDENT_BYTES = 1024 * 1024
MASK_TITLE = re.compile(r"TS18Ready_\d+_[0-9a-f]{32}")
PHASE = re.compile(r"^phase=([a-z0-9._-]+) elapsed=(\d+) process=(-?\d+)(?: (.*))?$")
MEDIA = re.compile(r"^(\d+)ms ([^/ ]+)/(\S+)(?: · (.*?))?(?: uid=\d+)?$")
START_PROC = re.compile(r"^Start proc (\d+):([^/\s]+)/\S+ for ([\w ]+?)(?: \{|$| [\w.]+/)")
KV = re.compile(r"([A-Za-z_]+)=(\S+)")


def safe_parts(name: str) -> list[str]:
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("..", "") for part in path.parts):
        raise ValueError(f"Unsafe archive entry: {name}")
    return [part for part in path.parts if part != "."]


def run_key(parts: Iterable[str]) -> str:
    for part in parts:
        if RUN_DIR.fullmatch(part):
            return part
    return "unscoped"


def order(match: re.Match) -> tuple[str, int]:
    return match.group(1), int(match.group(2))


def file_key(parts: list[str]) -> tuple | None:
    """Order key for a capture file this tool reads, or None. Incident files only count inside
    an input-incident/ folder; their dumps are reduced to launcher mask titles, never copied."""
    if not parts:
        return None
    match = LOG_FILE.fullmatch(parts[-1])
    if match:
        return order(match)
    if len(parts) >= 2 and parts[-2] == "input-incident" and INCIDENT_FILE.fullmatch(parts[-1]):
        return "incident", parts[-1]
    return None


def iter_logs(paths: list[Path], errors: list[dict]) -> Iterator[tuple[str, tuple[str, int], bytes]]:
    """Yield (run, file-order, bytes) per captured logcat file, bounded; unreadable inputs go to errors."""
    def read_loose(path, parts):
        try:
            data = _read(path)
        except OSError as failure:
            errors.append(dict(input=path.name, error=type(failure).__name__, note="incomplete loose input"))
            return
        yield run_key(parts), file_key(parts), data

    for path in paths:
        if path.is_file() and file_key(list(path.resolve().parts)):
            yield from read_loose(path, list(path.resolve().parts))
        elif path.is_dir():
            for file in sorted(path.rglob("*")):
                # Relative to the parent so a single boot folder passed directly keeps its name.
                parts = list(file.relative_to(path.parent).parts)
                key = file_key(parts)
                if key and file.is_file() and not file.is_symlink():
                    yield from read_loose(file, parts)
        elif path.is_file():
            try:
                with tarfile.open(path, "r:*") as tar:
                    for member in tar:
                        parts = safe_parts(member.name)
                        key = file_key(parts)
                        if not key or not member.isfile() or member.issym() or member.islnk():
                            continue
                        handle = tar.extractfile(member)
                        if handle is not None:
                            yield run_key(parts), key, handle.read(MAX_LOG_BYTES)
            except (tarfile.ReadError, EOFError, OSError) as failure:
                # Keep whatever was read before the damage; report the input as incomplete.
                errors.append(dict(input=path.name, error=type(failure).__name__,
                                   note="not a readable archive or truncated; results may be partial"))
        else:
            raise FileNotFoundError(path)


def _read(path: Path) -> bytes:
    with path.open("rb") as handle:
        return handle.read(MAX_LOG_BYTES)


def parse_lines(blobs: list[bytes]) -> list[dict]:
    """Parse relevant lines once; lines replayed by a logcat restart are kept once.

    TS18Startup/TS18Media messages carry their own elapsedRealtime, so they are de-duplicated
    on (pid, tid, tag, message): a replay converted after a wall-clock step can carry a
    different monotonic stamp. Other lines are de-duplicated on the whole line.
    """
    seen, events = set(), []
    for blob in blobs:
        for raw in blob.decode("utf-8", "replace").splitlines():
            match = LINE.match(raw)
            if not match:
                continue
            tag, msg = match.group(6), match.group(7).rstrip()
            if tag not in TAGS and not (tag == "ActivityManager" and msg.startswith(AM_KEEP)):
                continue
            key = (match.group(3), match.group(4), tag, msg) if tag in ("TS18Startup", "TS18Media") else raw.strip()
            if key in seen:
                continue
            seen.add(key)
            millis = match.group(2)[:3].ljust(3, "0")
            events.append(dict(mono_ms=int(match.group(1)) * 1000 + int(millis), pid=int(match.group(3)),
                               level=match.group(5), tag=tag, msg=msg))
    events.sort(key=lambda e: e["mono_ms"])  # stable: equal timestamps keep file order
    return events


def kv(text: str) -> dict:
    return dict(KV.findall(text or ""))


def names(package: str) -> re.Pattern:
    """The package as a whole token (not a prefix of a longer package name)."""
    return re.compile(r"(?<![\w.])" + re.escape(package) + r"(?![\w.])")


def root_work(media: list[dict], nav: list[dict], as_elapsed, origin_ms: int | None) -> dict:
    """Count root-broker requests and one-shot root helper runs (F15: measure before optimising).

    Minutes are counted from the launcher process start when it was logged, otherwise from the
    first root event, so startup and later steady-state work can be compared directly."""
    broker, helper, times = {}, {}, []
    for entry in media:
        if entry["surface"] != "root-broker" or entry["event"] not in ("request", "result", "unconfirmed"):
            continue
        action = entry["detail"].get("action", "?")
        row = broker.setdefault(action, dict(requests=0, results=0, unconfirmed=0, max_result_ms=None, codes={}))
        if entry["event"] == "request":
            row["requests"] += 1
            times.append(("broker", entry["elapsed_ms"]))
        elif entry["event"] == "result":
            row["results"] += 1
            code = entry["detail"].get("code", "?")
            row["codes"][code] = row["codes"].get(code, 0) + 1
            if entry["detail"].get("elapsedMs", "").isdigit():
                row["max_result_ms"] = max(row["max_result_ms"] or 0, int(entry["detail"]["elapsedMs"]))
        else:
            row["unconfirmed"] += 1
    for event in nav:
        if not event["msg"].startswith("helper action="):
            continue
        d = kv(event["msg"])
        row = helper.setdefault(d.get("action", "?"), dict(runs=0, nonzero_exit=0, total_ms=0, max_ms=0))
        row["runs"] += 1
        if d.get("exit") not in ("0", None):
            row["nonzero_exit"] += 1
        if d.get("elapsedMs", "").isdigit():
            row["total_ms"] += int(d["elapsedMs"])
            row["max_ms"] = max(row["max_ms"], int(d["elapsedMs"]))
        times.append(("helper", as_elapsed(event["mono_ms"])))
    origin = origin_ms if origin_ms is not None else (min(t for _, t in times) if times else 0)
    minutes: dict[int, dict] = {}
    for kind, at in times:
        bucket = minutes.setdefault((at - origin) // 60000, dict(broker=0, helper=0))
        bucket[kind] += 1
    return dict(origin="process.start" if origin_ms is not None else "first-root-event",
                broker=broker, helper=helper,
                per_minute=[dict(minute=m, **minutes[m]) for m in sorted(minutes)])


def analyse_run(events: list[dict], incident: dict[str, bytes] | None = None) -> dict:
    phases, media, nav = {}, [], []
    first_owner = None
    offsets, boot_ids, process_starts = [], set(), 0
    for event in events:
        if event["tag"] == "TS18Startup":
            match = PHASE.match(event["msg"])
            if not match:
                continue
            name, elapsed = match.group(1), int(match.group(2))
            detail = kv(match.group(4))
            if name == "process.start":
                # Carries the process start time but is emitted at the first mark: not a clock sample.
                process_starts += 1
            else:
                offsets.append(elapsed - event["mono_ms"])
            if "boot_id" in detail:
                boot_ids.add(detail["boot_id"])
            if first_owner is None:
                first_owner = event["pid"]
            elif event["pid"] != first_owner or process_starts > 1:
                continue
            phases.setdefault(name, dict(elapsed_ms=elapsed, process_ms=int(match.group(3)),
                                         detail={k: v for k, v in detail.items() if k != "boot_id"}))
        elif event["tag"] == "TS18Media":
            match = MEDIA.match(event["msg"])
            if match:
                offsets.append(int(match.group(1)) - event["mono_ms"])
                media.append(dict(elapsed_ms=int(match.group(1)), mono_ms=event["mono_ms"], pid=event["pid"],
                                  surface=match.group(2), event=match.group(3), detail=kv(match.group(4)),
                                  text=(match.group(4) or "").strip()))
        elif event["tag"] == "TS18Nav":
            nav.append(event)

    offset = (sorted(offsets)[len(offsets) // 2]) if offsets else 0

    def as_elapsed(mono: int) -> int:
        return mono + offset

    operations, journals, launches, windowed, failures = [], [], [], [], []
    for event in nav:
        msg, at = event["msg"], event["mono_ms"]
        d = kv(msg)
        if msg.startswith("operation start "):
            operations.append(dict(mono_ms=at, transaction=d.get("transaction"), method=d.get("method"),
                                   goal=d.get("goal")))
        elif msg.startswith("launch-journal ") and d.get("phase") == "dispatching":
            journals.append(dict(mono_ms=at, transaction=d.get("transaction"), method=d.get("method")))
        elif msg.startswith("cold launch "):
            launches.append(dict(mono_ms=at, transaction=d.get("transaction"), mode=d.get("mode")))
        elif msg.startswith("windowed "):
            windowed.append(dict(mono_ms=at, transaction=d.get("transaction"), mode=d.get("mode")))
        elif msg.startswith("FAIL "):
            failures.append(dict(mono_ms=at, source="helper", code=msg.split()[1] if len(msg.split()) > 1 else "?"))
        elif msg.startswith("native navigation failed "):
            failures.append(dict(mono_ms=at, source="controller-latch", code=d.get("detail", "?")))
        elif msg.startswith("focus reason="):
            failures.append(dict(mono_ms=at, source="helper-focus", code=d.get("reason", "?")))

    # One row per helper cold launch. Transaction ids restart with each controller, so a match
    # never crosses the next operation start or cold launch that reuses the same id. The last
    # "dispatching" journal (logged before am start, and again after an option fallback) gives
    # the method actually used and the dispatch time; the "cold launch" line follows am start.
    cold = []
    for launch in launches:
        tx = launch["transaction"]
        previous = max([l["mono_ms"] for l in launches if l["transaction"] == tx and l["mono_ms"] < launch["mono_ms"]]
                       + [o["mono_ms"] for o in operations if o["transaction"] == tx and o["mono_ms"] <= launch["mono_ms"]]
                       + [-1])
        journal = next((j for j in reversed(journals) if j["transaction"] == tx
                        and previous <= j["mono_ms"] <= launch["mono_ms"]), None)
        boundary = min([l["mono_ms"] for l in launches if l["transaction"] == tx and l["mono_ms"] > launch["mono_ms"]]
                       + [o["mono_ms"] for o in operations if o["transaction"] == tx and o["mono_ms"] > launch["mono_ms"]]
                       + [float("inf")])
        done = next((w for w in windowed if w["transaction"] == tx
                     and launch["mono_ms"] <= w["mono_ms"] < boundary), None)
        dispatch = journal["mono_ms"] if journal else launch["mono_ms"]
        method = journal["method"] if journal else None
        cold.append(dict(transaction=tx, method=method, logged_mode=launch["mode"],
                         fullscreen_first=(method == "N2") if method else (launch["mode"] == "1"),
                         dispatch_source="launch-journal" if journal else "cold-launch-line",
                         am_start_ms=launch["mono_ms"] - dispatch,
                         windowed_mode=done["mode"] if done else None,
                         dispatch_to_windowed_ms=(done["mono_ms"] - dispatch) if done else None,
                         dispatch_mono_ms=dispatch))

    # Consent age at each dispatch: only the latest accepted sample can establish ON.
    accepted = [m for m in media if m["surface"] == "compact-startup" and m["event"] == "accepted-evidence"]
    consent = []
    for launch in cold:
        at = as_elapsed(launch["dispatch_mono_ms"])
        prior = [m for m in accepted if m["elapsed_ms"] <= at]
        last_on = prior[-1] if prior and prior[-1]["detail"].get("consent") == "ON" else None
        sampled = last_on["detail"].get("sampledAt", "") if last_on else ""
        age = at - int(sampled) if sampled.isdigit() else None
        consent.append(dict(transaction=launch["transaction"], consent_age_ms=age,
                            within_window=None if age is None else 0 <= age < CONSENT_WINDOW_MS,
                            latest_consent=prior[-1]["detail"].get("consent") if prior else None))

    yields = [dict(elapsed_ms=m["elapsed_ms"], event=m["event"], cause=m["detail"].get("cause"),
                   affects_cold_start=m["detail"].get("affectsColdStart"))
              for m in media if m["surface"] == "navigation" and m["event"] in ("automatic-cold-yield",
                                                                                  "automatic-cold-rearm")]
    consent_values = sorted({m["detail"].get("consent", "?") for m in accepted})
    first_input = phases.get("home.first_input", {}).get("elapsed_ms")
    first_dispatch = as_elapsed(cold[0]["dispatch_mono_ms"]) if cold else None
    cold_yields = [y for y in yields if y["event"] == "automatic-cold-yield" and y["affects_cold_start"] == "true"]
    inference = []
    if offsets and max(offsets) - min(offsets) > CLOCK_DIVERGENCE_MS:
        inference.append(f"elapsedRealtime and logcat monotonic diverged by {max(offsets) - min(offsets)} ms in "
                         "this capture (suspend or a replayed buffer); treat monotonic-derived durations and "
                         "consent ages with caution.")
    if process_starts > 1:
        inference.append(f"{process_starts} launcher process starts were logged; phases show the first process only "
                         "and attempt/transaction ids restart per process.")
    if not cold and first_input is not None and "ON" in consent_values:
        if cold_yields:
            inference.append("No helper cold launch; automatic Maps start yielded to input "
                             f"(cause={cold_yields[0]['cause']}).")
        elif yields:
            inference.append("No helper cold launch although consent=ON and HOME input were observed; this build "
                             "traces yields but none affecting cold start was logged, so look for another blocker.")
        else:
            inference.append("No helper cold launch although consent=ON was observed and HOME input occurred; "
                             "consistent with the HOME-input automatic yield (finding A) on builds that do not "
                             "trace yields."
                             + (" Helper/controller failures were also logged and are an alternative explanation."
                                if failures else ""))
    if cold and first_input is not None and first_input < first_dispatch:
        inference.append("HOME input preceded the first cold-launch dispatch; under the input-yield rule that "
                         "dispatch should follow a Retry, a HOME return or an explicit request. Check for one.")
    if any(c["fullscreen_first"] for c in cold):
        inference.append("At least one cold launch was fullscreen-first (N2 dispatch); dispatch_to_windowed_ms "
                         "bounds how long it could cover HOME.")
    if any(c["within_window"] is False for c in consent):
        inference.append("A cold launch was dispatched outside the 8 s consent window; check clock divergence "
                         "before treating this as a defect.")

    binds, unattached = browser_binds(media, [e for e in events if e["tag"] not in ("TS18Startup", "TS18Media",
                                                                                       "TS18Nav")])
    for bind in binds:
        if bind["inference"]:
            inference.append(f"Browser attempt {bind['attempt']} ({bind['package']}): {bind['inference']}")

    masks = mask_intervals(media)
    samples = incident_samples(incident or {}, masks)
    for mask in masks:
        if mask["removal"] != "removed":
            inference.append(f"Launcher mask {short(mask['title'])}: removal {mask['removal']} "
                             f"(attached at {mask['attached_ms']} ms).")
    for sample in samples:
        for seen in sample["mask_windows"]:
            if seen["trace_state"] == "removed-before-dump":
                inference.append(f"Input-incident sample {sample['sample']}: launcher mask {short(seen['title'])} "
                                 f"was still listed by {seen['source']} {seen['since_removed_ms']} ms after the "
                                 "launcher recorded its removal; this supports the stale-mask hypothesis (F13).")
            elif seen["trace_state"] == "listed-after-unconfirmed-removal":
                inference.append(f"Input-incident sample {sample['sample']}: launcher mask {short(seen['title'])} "
                                 f"was listed by {seen['source']} {seen['since_removed_ms']} ms after a removal the "
                                 "launcher could not confirm; a surviving mask window is consistent with F13.")
            elif seen["trace_state"] == "unknown-to-trace":
                inference.append(f"Input-incident sample {sample['sample']}: launcher mask {short(seen['title'])} "
                                 f"was listed by {seen['source']} but its attach/removal is not in the captured "
                                 "launcher trace.")

    return dict(
        boot_ids=sorted(boot_ids),
        launcher_process_starts=process_starts,
        clock_offset_ms=dict(min=min(offsets), median=offset, max=max(offsets)) if offsets else None,
        phases=phases,
        operations=operations,
        cold_launches=cold,
        consent_at_launch=consent,
        consent_values_observed=consent_values,
        yields=yields,
        failures=failures,
        browser_binds=binds,
        browser_outcomes_without_attempt=unattached,
        first_dispatch_minus_first_input_ms=(first_dispatch - first_input)
        if first_input is not None and first_dispatch is not None else None,
        masks=masks,
        input_incident_samples=samples,
        root_work=root_work(media, nav, as_elapsed,
                            phases["process.start"]["elapsed_ms"] if "process.start" in phases else None),
        inference=inference,
    )


def short(title: str) -> str:
    return title[:10] + "…" + title[-6:] if len(title) > 20 else title


def mask_intervals(media: list[dict]) -> list[dict]:
    """Pair the launcher's own startup-mask attach/removal traces (elapsedRealtime)."""
    intervals, open_by_title = [], {}
    for m in media:
        if m["surface"] != "startup-loader" or not m["text"]:
            continue
        title = m["text"].split()[0]
        if m["event"] == "mask-attached":
            bounds = m["text"].split("bounds=", 1)[1] if "bounds=" in m["text"] else None
            interval = dict(title=title, bounds=bounds, attached_ms=m["elapsed_ms"], removed_ms=None,
                            hold_ms=None, removal="open-at-end-of-capture")
            intervals.append(interval)
            open_by_title[title] = interval
        elif m["event"] in ("mask-removed", "mask-removal-unconfirmed") and title in open_by_title:
            interval = open_by_title.pop(title)
            interval["removed_ms"] = m["elapsed_ms"]
            interval["hold_ms"] = m["elapsed_ms"] - interval["attached_ms"]
            interval["removal"] = "removed" if m["event"] == "mask-removed" else (
                "unconfirmed " + " ".join(f"{k}={v}" for k, v in m["detail"].items()))
    return intervals


def incident_samples(files: dict[str, bytes], masks: list[dict]) -> list[dict]:
    """Compare launcher mask windows listed in input-incident dumps with the launcher's own trace.

    SAMPLES.tsv times come from /proc/uptime (boot time, the same clock as elapsedRealtime).
    Only TS18Ready_ mask titles are taken from the dumps.
    """
    table = files.get("SAMPLES.tsv")
    if not table:
        return []
    samples = []
    for row in table.decode("utf-8", "replace").splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 5 or not cols[0].isdigit():
            continue
        try:
            spans = {"dumpsys input": (float(cols[1]), float(cols[2])),
                     "dumpsys window": (float(cols[3]), float(cols[4]))}
        except ValueError:
            continue
        sample = dict(sample=cols[0], start_ms=int(spans["dumpsys input"][0] * 1000), mask_windows=[])
        for source, name in (("dumpsys input", f"{cols[0]}-input.txt"), ("dumpsys window", f"{cols[0]}-windows.txt")):
            column = 5 if source == "dumpsys input" else 6
            if len(cols) <= column or cols[column] != "0" or not files.get(name):
                sample.setdefault("incomplete", []).append(source)
                continue
            text = files[name][:MAX_INCIDENT_BYTES].decode("utf-8", "replace")
            start, end = (int(v * 1000) for v in spans[source])
            for title in sorted(set(MASK_TITLE.findall(text))):
                mine = [m for m in masks if m["title"] == title and m["attached_ms"] <= end]
                if not mine:
                    state, since = "unknown-to-trace", None
                elif mine[-1]["removed_ms"] is not None and mine[-1]["removed_ms"] < start:
                    since = start - mine[-1]["removed_ms"]
                    state = ("removed-before-dump" if mine[-1]["removal"] == "removed"
                             else "listed-after-unconfirmed-removal")
                else:
                    state, since = "attached-per-trace", None
                sample["mask_windows"].append(dict(source=source, title=title, trace_state=state,
                                                   since_removed_ms=since))
        samples.append(sample)
    return samples


def classify_bind_line(event: dict, package: str, client_pid: int | None, owner: str | None) -> str | None:
    """Label one framework/server line for an attempt; None when it is not attributable to it.

    owner is the package whose process held the line's pid at that time (from Start proc lines),
    or None when unknown.
    """
    tag, msg = event["tag"], event["msg"]
    if tag in SERVER_TAGS:
        # Server lines never name the server package; attribute them by pid only.
        if owner is not None and owner != package:
            return None
        prefix = "server:" if owner == package else "unattributed-server:"
        if tag == "TS18Browser":
            d = kv(msg)
            phase = d.get("phase")
            if phase == "create":
                return prefix + "create"
            if phase == "token":
                return prefix + f"token ready={d.get('ready')}"
            if phase == "bind" and d.get("action") == BROWSER_ACTION:
                return prefix + f"bind binder={d.get('binder')} token={d.get('token')}"
            if phase == "root" and d.get("client") == LAUNCHER:
                return prefix + f"root token={d.get('token')}"
            return None
        # On API29 a framework MediaBrowser reaches a MediaBrowserServiceCompat through its
        # framework MediaBrowserService delegate, which logs under "MediaBrowserService".
        if msg.startswith(f"No root for client {LAUNCHER} "):
            return prefix + "no-root"
        if msg.startswith("Calling onConnect() failed") and f"pkg={LAUNCHER}" in msg:
            return prefix + "onConnect-delivery-failed"
        return None
    if not names(package).search(msg):
        return None
    if tag == "ActivityManager":
        match = START_PROC.match(msg)
        if match and match.group(2).split(":")[0] == package:
            return f"framework:start-proc pid={match.group(1)} for={match.group(3).strip()}"
        if msg.startswith("Background start not allowed"):
            return "framework:background-start-denied"
        if msg.startswith("Unable to start service"):
            return "framework:unable-to-start-service"
        if msg.startswith("Process ") and "has died" in msg:
            return "framework:process-died"
        return None
    if tag == "MediaBrowser" and client_pid is not None and event["pid"] == client_pid:
        if msg.startswith("Failed binding to service"):
            return "client:bindService-threw"
        if msg.startswith("onConnectFailed for"):
            return "client:onConnectFailed"
        if msg.startswith("RemoteException during connect for"):
            # AOSP 10 logs this text from both connect (onServiceConnected) and disconnect().
            return "client:remote-exception-connect-or-disconnect"
    return None


def browser_binds(media: list[dict], lines: list[dict]) -> tuple[list[dict], list[dict]]:
    """Order each launcher browser connect attempt against framework and server evidence."""
    attempts, unattached = [], []
    for m in media:
        if m["surface"] != "m2" or m["event"] != "start-diagnostic":
            continue
        words = m["text"].split()
        if not words:
            continue
        package, detail = words[0], kv(m["text"])
        if detail.get("phase") == "connect-request":
            attempts.append(dict(package=package, attempt=detail.get("attempt"), mono_ms=m["mono_ms"],
                                 client_pid=m["pid"], outcome=None, steps=[]))
        elif "outcome" in detail:
            outcome = dict(result=detail["outcome"], phase=detail.get("phase"), reason=detail.get("reason"),
                           elapsed_ms=detail.get("elapsedMs"))
            target = None
            if "attempt" in detail:
                target = next((a for a in reversed(attempts) if a["package"] == package and a["outcome"] is None
                               and a["attempt"] == detail["attempt"] and a["client_pid"] == m["pid"]), None)
            if target is None:
                # Resolution/user-locked outcomes are logged before any attempt exists.
                unattached.append(dict(package=package, mono_ms=m["mono_ms"], **outcome))
            else:
                target["outcome"] = dict(outcome, at_ms=m["mono_ms"] - target["mono_ms"])
                target["outcome_mono_ms"] = m["mono_ms"]

    starts = []  # (mono, pid, package) from Start proc lines, in time order
    for line in lines:
        if line["tag"] == "ActivityManager":
            match = START_PROC.match(line["msg"])
            if match:
                starts.append((line["mono_ms"], int(match.group(1)), match.group(2).split(":")[0]))

    def owner(pid: int, at: int) -> str | None:
        found = None
        for mono, start_pid, package in starts:
            if mono > at:
                break
            if start_pid == pid:
                found = package
        return found

    for attempt in attempts:
        begin = attempt["mono_ms"]
        end = begin + BIND_WINDOW_MS
        later = [a["mono_ms"] for a in attempts if a["package"] == attempt["package"] and a["mono_ms"] > begin]
        if later:
            end = min(end, later[0])
        if "outcome_mono_ms" in attempt:
            end = min(end, attempt.pop("outcome_mono_ms") + OUTCOME_SLACK_MS)
        server_pids = {pid for _, pid, package in starts if package == attempt["package"]}
        attempt["server_pids"] = sorted(server_pids)
        for line in lines:
            if begin <= line["mono_ms"] < end:
                line_owner = owner(line["pid"], line["mono_ms"])
                if (line["tag"] in SERVER_TAGS and line_owner is None
                        and any(p == attempt["package"] and mono <= line["mono_ms"] for mono, _, p in starts)):
                    continue  # the package's own process is known and this pid is not it
                label = classify_bind_line(line, attempt["package"], attempt["client_pid"], line_owner)
                if label:
                    attempt["steps"].append(dict(at_ms=line["mono_ms"] - begin, step=label))
        attempt["inference"] = interpret(attempt)
    return attempts, unattached


def interpret(attempt: dict) -> str:
    steps = [s["step"] for s in attempt["steps"]]
    labels = [s.split()[0] for s in steps]
    result = attempt["outcome"]["result"] if attempt["outcome"] else None
    unattributed = any(label.startswith("unattributed-server:") for label in labels)
    # AOSP 10 MediaBrowser calls onConnectionFailed only when bindService returns false or throws
    # (before the server is involved), or when the service sends onConnectFailed, which the
    # framework MediaBrowserService does only for a null onGetRoot.
    if result == "failed":
        if "server:no-root" in labels or "client:onConnectFailed" in labels:
            return ("the service refused the client: onGetRoot returned null (AOSP 10 sends onConnectFailed "
                    "only for a null root).")
        if "client:bindService-threw" in labels:
            return "bindService threw on the client before the service was involved."
        if any(label.startswith("server:") for label in labels):
            return ("server lines exist but no refusal was logged; AOSP 10 has no other failure path after "
                    "binding, so check capture completeness.")
        return ("no attributable server or refusal evidence: consistent with bindService returning false on the "
                "client (silent in AOSP 10), or with service lines that were not captured."
                + (" Unattributed server lines exist because the server process start was not captured."
                   if unattributed else ""))
    if result is None:
        if "server:root" in labels and "server:root token=false" in steps:
            return ("the root was requested before the session token existed; the framework service sends no "
                    "onConnect while its session is unset, so the client waits.")
        if "client:remote-exception-connect-or-disconnect" in labels:
            return ("a RemoteException was logged around connect or disconnect; after connect it ends as a "
                    "suspension, which the launcher reports without an outcome line.")
        return "no outcome logged for this attempt inside the capture."
    return ""


def analyse(paths: list[Path]) -> dict:
    grouped: dict[str, list[tuple[tuple, bytes]]] = {}
    incidents: dict[str, dict[str, bytes]] = {}
    errors: list[dict] = []
    for run, file_order, blob in iter_logs(paths, errors):
        if file_order[0] == "incident":
            incidents.setdefault(run, {})[file_order[1]] = blob[:MAX_INCIDENT_BYTES]
        else:
            grouped.setdefault(run, []).append((file_order, blob))
    for run in incidents:
        grouped.setdefault(run, [])
    runs = {}
    for run, blobs in sorted(grouped.items()):
        result = analyse_run(parse_lines([blob for _, blob in sorted(blobs, key=lambda item: item[0])]),
                             incidents.get(run))
        if run == "unscoped" and len(result["boot_ids"]) > 1:
            raise ValueError("Logs from several boots have no boot-<n>-<id>/ folder to separate them; "
                             "pass each boot's files separately.")
        runs[run] = result
    return dict(schema="ts18-startup-authority-timeline/3", runs=runs, input_errors=errors,
                note="Observations from captured log lines only; not a functional or device qualification.")


def cell(value) -> str:
    return str(value).replace("|", "\\|")


def markdown(report: dict) -> str:
    out = ["# TS18 startup authority timeline", "", report["note"], ""]
    for failure in report["input_errors"]:
        out.append(f"- **Input problem:** `{cell(failure['input'])}` {failure['error']}: {failure['note']}")
    if report["input_errors"]:
        out.append("")
    for run, r in report["runs"].items():
        out += [f"## {run}", "", f"- Boot IDs logged by launcher: {', '.join(r['boot_ids']) or 'none'}",
                f"- Launcher process starts logged: {r['launcher_process_starts']}",
                f"- Clock offset elapsed−monotonic (ms): {r['clock_offset_ms']}",
                f"- Consent values observed: {', '.join(r['consent_values_observed']) or 'none'}",
                "- First cold-launch dispatch minus first HOME input (ms; negative = dispatch first): "
                f"{r['first_dispatch_minus_first_input_ms']}", "",
                "| Phase | elapsed ms | since process ms | detail |", "|---|---|---|---|"]
        for name, p in sorted(r["phases"].items(), key=lambda item: item[1]["elapsed_ms"]):
            detail = " ".join(f"{k}={v}" for k, v in p["detail"].items())
            out.append(f"| `{cell(name)}` | {p['elapsed_ms']} | {p['process_ms']} | {cell(detail)} |")
        out += ["", "| Transaction | method | fullscreen-first | am start ms | dispatch→windowed ms | "
                "windowed mode | consent age ms | in window |", "|---|---|---|---|---|---|---|---|"]
        for launch, consent in zip(r["cold_launches"], r["consent_at_launch"]):
            out.append(f"| {cell(launch['transaction'])} | {cell(launch['method'])} | {launch['fullscreen_first']} | "
                       f"{launch['am_start_ms']} | {launch['dispatch_to_windowed_ms']} | "
                       f"{cell(launch['windowed_mode'])} | {consent['consent_age_ms']} | {consent['within_window']} |")
        if not r["cold_launches"]:
            out.append("| (no helper cold launch observed) | | | | | | | |")
        out.append("")
        for y in r["yields"]:
            out.append(f"- `{y['event']}` at {y['elapsed_ms']} ms cause={cell(y['cause'])} "
                       f"affectsColdStart={y['affects_cold_start']}")
        for bind in r["browser_binds"]:
            outcome = bind["outcome"] or {}
            out.append(f"- Browser connect `{cell(bind['package'])}` attempt {bind['attempt']}: "
                       f"outcome={outcome.get('result')} phase={outcome.get('phase')} "
                       f"elapsedMs={outcome.get('elapsed_ms')}")
            for step in bind["steps"]:
                out.append(f"  - +{step['at_ms']} ms {step['step']}")
        for other in r["browser_outcomes_without_attempt"]:
            out.append(f"- Browser outcome without attempt `{cell(other['package'])}`: {other['result']} "
                       f"phase={other['phase']} reason={other['reason']}")
        for mask in r["masks"]:
            out.append(f"- Launcher mask `{short(mask['title'])}` attached at {mask['attached_ms']} ms, "
                       f"held {mask['hold_ms']} ms, removal: {cell(mask['removal'])}")
        for sample in r["input_incident_samples"]:
            seen = ", ".join(f"{w['source']}: {short(w['title'])} {w['trace_state']}" for w in sample["mask_windows"])
            if sample.get("incomplete"):
                seen = (seen + " " if seen else "") + "incomplete: " + ", ".join(sample["incomplete"])
            out.append(f"- Input-incident sample {sample['sample']} at {sample['start_ms']} ms: "
                       f"{seen or 'no launcher mask window listed'}")
        work = r["root_work"]
        if work["broker"] or work["helper"]:
            out += ["", f"Root work (minutes from {work['origin']}):", "",
                    "| Kind | action | count | not confirmed / non-zero exit | max ms | codes |", "|---|---|---|---|---|---|"]
            for action, row in sorted(work["broker"].items()):
                codes = " ".join(f"{k}:{v}" for k, v in sorted(row["codes"].items()))
                out.append(f"| broker | `{cell(action)}` | {row['requests']} | {row['unconfirmed']} | "
                           f"{row['max_result_ms']} | {cell(codes)} |")
            for action, row in sorted(work["helper"].items()):
                out.append(f"| helper | `{cell(action)}` | {row['runs']} | {row['nonzero_exit']} | {row['max_ms']} | |")
            out.append("")
            out.append("- Per minute (broker/helper): " + ", ".join(
                f"{m['minute']}: {m['broker']}/{m['helper']}" for m in work["per_minute"]))
            out.append("")
        for f in r["failures"]:
            out.append(f"- Failure ({f['source']}) code `{cell(f['code'])}` at monotonic {f['mono_ms']} ms")
        for note in r["inference"]:
            out.append(f"- *Inference:* {note}")
        out.append("")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, default=Path("TS18-Startup-Authority-Timeline.md"))
    args = parser.parse_args()
    json_path = args.output.with_suffix(".json")
    if json_path == args.output:
        parser.error("--output must not end in .json; the JSON report is written next to it")
    report = analyse(args.inputs)
    args.output.write_text(markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Wrote {args.output} and {json_path}; runs={len(report['runs'])}; input_errors={len(report['input_errors'])}")


if __name__ == "__main__":
    main()
