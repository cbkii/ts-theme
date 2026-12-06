#!/usr/bin/env python3
"""Read-only startup-authority timeline for TS18 physical-validation logcat captures.

Input: a reassembled v3.x ``.tar.gz``, an evidence directory holding ``boot-<n>-<id>/``
folders, or one or more plain ``target-logcat-*.txt`` files captured with
``-v threadtime -v monotonic``. No device access; nothing is modified.

Only launcher-owned tags (TS18Startup, TS18Media, TS18Nav) are parsed. Map, location,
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
TAGS = {"TS18Startup", "TS18Media", "TS18Nav"}
LINE = re.compile(r"^\s*(\d+)\.(\d+)\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(\S+?)\s*:\s(.*)$")
RUN_DIR = re.compile(r"boot-([123])-([0-9a-f-]{8,64})")
LOG_FILE = re.compile(r"target-logcat-(\d+)\.txt")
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


def iter_logs(paths: list[Path]) -> Iterator[tuple[str, int, bytes]]:
    """Yield (run, file-order, bytes) for every target-logcat file, bounded per file."""
    for path in paths:
        if path.is_file() and LOG_FILE.fullmatch(path.name):
            yield run_key(path.resolve().parts), int(LOG_FILE.fullmatch(path.name).group(1)), _read(path)
        elif path.is_dir():
            for file in sorted(path.rglob("target-logcat-*.txt")):
                match = LOG_FILE.fullmatch(file.name)
                if match and file.is_file() and not file.is_symlink():
                    yield run_key(file.relative_to(path).parts), int(match.group(1)), _read(file)
        elif path.is_file():
            with tarfile.open(path, "r:*") as tar:
                for member in tar:
                    parts = safe_parts(member.name)
                    match = LOG_FILE.fullmatch(parts[-1]) if parts else None
                    if not match or not member.isfile() or member.issym() or member.islnk():
                        continue
                    handle = tar.extractfile(member)
                    if handle is not None:
                        yield run_key(parts), int(match.group(1)), handle.read(MAX_LOG_BYTES)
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
            if not match or match.group(6) not in TAGS:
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
                                  event=match.group(3), detail=kv(match.group(4))))
        else:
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
        first_launch_minus_first_input_ms=(first_launch - first_input)
        if first_input is not None and first_launch is not None else None,
        inference=inference,
    )


def analyse(paths: list[Path]) -> dict:
    grouped: dict[str, list[tuple[int, bytes]]] = {}
    for run, order, blob in iter_logs(paths):
        grouped.setdefault(run, []).append((order, blob))
    runs = {}
    for run, blobs in sorted(grouped.items()):
        runs[run] = analyse_run(parse_lines([blob for _, blob in sorted(blobs, key=lambda item: item[0])]))
    return dict(schema="ts18-startup-authority-timeline/1", runs=runs,
                note="Observations from launcher log lines only; not a functional or device qualification.")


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
