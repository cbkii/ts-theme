# TS18 physical validation

Read [START-HERE.md](START-HERE.md) for the complete phased procedure. Normal capture is unattended. Source builds require a final immutable APK selection; unpinned identities cannot pass qualification.

Startup mode requests up to three 45-second silent clips at 640×360 and 600 kb/s on each
of three distinct boots. It keeps heavy probes out of the first 90 seconds. Screen content
may include locations and notifications. Keep shared Download files private.

For a quiet comparison use `CAPTURE_MODE=validation` (up to seven clips, with a 90-second
delay on boot 2). Use `CAPTURE_MODE=lean` for up to two clips on boot 3 only. To omit all pixels, put the single data line `CAPTURE_MODE=logs_only` in
`Download/TS18-Validation-v3.8.0/CAPTURE_MODE.conf` before the next run to omit video.
Delete that optional configuration file to restore startup recordings. It is parsed as data,
never sourced or executed. Do not use logs-only mode for a map-pixel or metadata-onset test.

Each compressed part is at most 20,000,000 bytes; up to five parts fit the 100 MB archive bound.
Three raw runs are bounded to 96 MB. Follow-up captures are exported separately.
