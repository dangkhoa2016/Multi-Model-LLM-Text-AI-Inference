# Known limitations

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](LIMITATIONS.vi.md)

The gateway defaults to CPU mock. Private GPU workers run when the operator selects the corresponding mode. The public catalog describes model configuration. See the [qualification matrix](QUALIFICATION_MATRIX.md) for per-model deployment evidence and the [model catalog](MODEL_CATALOG.md) for weight revisions.

Output quality, throughput under load, actual USD cost and production SLA remain unverified. HTTP rate limits, lockout, audit counters and in-flight admission are process-local. Remote GPU heartbeat, encrypted prompt storage and automatic retention remain unimplemented.
