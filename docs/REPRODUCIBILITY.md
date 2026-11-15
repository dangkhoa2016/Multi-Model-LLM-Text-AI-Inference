# Reproducibility

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](REPRODUCIBILITY.vi.md)

From a clean checkout use Python 3.11/3.12 and the CPU setup in [Deployment](DEPLOYMENT.md). Run the offline tests, lint and structure checks; no GPU or model weights are needed. Live cross-process PostgreSQL tests require an **isolated** PostgreSQL 15 test database with Alembic migrations. Record commit SHA, dependency versions and CI run.

The [GPU API notebook](../notebooks/gpu_api_comparison.ipynb) compares real responses from configured private GPU gateways. For reproducibility, record the selected case IDs, model revisions and generation settings alongside the measurements.


**Dependency evidence:** CI now uploads `resolved-cpu-deps-py3.11` and `resolved-cpu-deps-py3.12` artifacts from `pip list --format=freeze`, retained for 30 days. Save the artifact with its CI run ID and source SHA when reproducing an exact environment. This is a per-run snapshot, not a permanent lockfile.

Each artifact contains `resolved-cpu-deps.txt` and `resolved-cpu-deps-metadata.json`. The metadata records the tested source SHA, run ID/attempt, run URL, repository, Python version and platform; it captures only these explicit non-secret fields. Download both files before the 30-day expiry and keep them together in the acceptance archive. Check the recorded run conclusion separately: a captured dependency snapshot alone does not prove the tests passed. Reproduction also needs the recorded source revision and compatible operating-system/PostgreSQL versions.
