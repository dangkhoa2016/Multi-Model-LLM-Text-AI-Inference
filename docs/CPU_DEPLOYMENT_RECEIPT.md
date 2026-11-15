# Remote CPU mock validation — sanitized summary

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](CPU_DEPLOYMENT_RECEIPT.vi.md)

**Date recorded:** 18 November 2026. **Source scope:** gateway version 1.0.0, before this documentation update. **Deployment SHA:** not independently published or bound to this source commit.

**Accepted behavior:** one controlled request reached an optional remote Modal **CPU synthetic mock** worker; the gateway persisted the provider call identifier, reconciled the result, and verified the expected idempotency/replay behavior. The gateway was returned to local `mock` mode after the exercise.

**Evidence boundary:** this is a sanitized owner acceptance summary, not public raw proof. Private URLs, call IDs, credentials and PostgreSQL dumps are intentionally excluded. It does not establish a deployed GPU worker, model weights, real text inference, throughput, quality, cost or a production SLA.

For independently reproducible source checks, see [Qualification](QUALIFICATION_MATRIX.md), [CI evidence](EVIDENCE_INDEX.md), and [CPU API tests](../tests/test_api.py).
