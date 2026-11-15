# Evidence index

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](EVIDENCE_INDEX.vi.md)

## Source revisions

| Reference | Revision | Scope |
|---|---|---|
| Current checkout | `git rev-parse HEAD` | Source and documentation in this checkout |
| Current local `v1.0.0` tag object | `git rev-parse refs/tags/v1.0.0` | Compare against the remote tag before claiming current release identity |
| Commit targeted by `v1.0.0` | `git rev-parse 'v1.0.0^{commit}'` | The versioned source snapshot |

The version badge is static; CI checks that its displayed value matches `VERSION` and `pyproject.toml` (the badge does not fetch version values dynamically). To compare the GitHub and local tags, use `git ls-remote origin refs/tags/v1.0.0 'refs/tags/v1.0.0^{}'` and `git rev-parse v1.0.0 'v1.0.0^{commit}'`. A local tag may still reference a previously fetched snapshot.

## Recorded CI runs

### Verify the current checkout (not a historical run)

Compare `git rev-parse HEAD` with the tested SHA in [the CI workflow history](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml). With an authenticated GitHub CLI, from the repository root, run:

```bash
gh run list --repo dangkhoa2016/Multi-Model-LLM-Text-AI-Inference --workflow ci.yml \
  --commit "$(git rev-parse HEAD)" --limit 10 --json databaseId,headSha,status,conclusion
```

Check `headSha` equals the checkout HEAD and inspect all three jobs for a completed successful run. The table below lists historical CI evidence for the SHA shown in each row; it does not certify any later amended commit.

| Run | Tested SHA | Result |
|---|---|---|
| [CI main 45040005373](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45040005373) | `79cc786ee63494413246c8415ff7e8b99552a8b4` | **3/3 passed**; Python 3.11/3.12 with PostgreSQL and clean quickstart; historical preceding SHA only |
| [CI tag 45040005389](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45040005389) | `79cc786ee63494413246c8415ff7e8b99552a8b4` | **3/3 passed**; tag-triggered run for the same preceding SHA only |
| [CI main R6 45019846152](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45019846152) | `3e91f29426f06f055866126c347991e2fc91c5b7` | **3/3 passed**; Python 3.11/3.12, PostgreSQL and clean quickstart, historical R6 SHA only |
| [CI tag R6 45019845424](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45019845424) | `3e91f29426f06f055866126c347991e2fc91c5b7` | **3/3 passed**; tag-triggered R6 on historical SHA only |
| [CI main 45012597263](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45012597263) | `39a8b69ec0f48c12465ee0297fd2e16d960400a3` | **3/3 passed**; Python 3.11/3.12 with PostgreSQL and clean quickstart, previous published SHA before this review |
| [CI tag 45012596724](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45012596724) | `39a8b69ec0f48c12465ee0297fd2e16d960400a3` | **3/3 passed**; tag-triggered verification on that exact previous SHA |
| [CI main 45011126001](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45011126001) | `5bc18a95cc210555697a96dd1e4165829421d0ed` | **3/3 passed**; Python 3.11/3.12 + PostgreSQL and clean quickstart, source before this review |
| [CI tag 45011125941](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45011125941) | `5bc18a95cc210555697a96dd1e4165829421d0ed` | **3/3 passed**; independent tag-triggered workflow for the same source SHA |
| [CI run 45006238060](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45006238060) | `3e3dec9d97474151798a95e4175c665269c0d8df` | **3/3 passed**; Python 3.11/3.12 with PostgreSQL and clean quickstart, previous published SHA before this documentation update |
| [CI run 45003261232](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45003261232) | `80b5d0eeb4a53238c6b20d6f059b927dae05658d` | **3/3 passed**; Python 3.11/3.12 with PostgreSQL and clean quickstart, prior to the subsequent review rewrite |
| [CI run 44997173509](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44997173509) | `fa85a3f4ced07afc0151682e88349fb4be695972` | **3/3 passed**, original Nov 22 source before the earlier documentation correction |
| [CI run 44917181147](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44917181147) | `9ff26d1d972804ab32f5ffa77b6425d83d684764` | 3/3 jobs passed with Python 3.11/3.12, PostgreSQL 15 and the SQLite quickstart |
| [CI run #59](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44910389533) | `b077542f8fac872dd950b251fd9cfa1333befb43` | 3/3 jobs passed with Python 3.11/3.12, PostgreSQL 15 and the SQLite quickstart |
| [CI run #58](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44908030403) | `9490bd190dfc2cb37e26bd2f38b9539bd928f96d` | 3/3 jobs passed with Python 3.11/3.12, PostgreSQL 15 and the SQLite quickstart |
| [Historical CI run 44286649297](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44286649297) | `220881f745b4d9c4ad417948845ee592e15e3128` | 3/3 jobs passed, including Python 3.11/3.12 with PostgreSQL 15 and the separate quickstart |

The [v1.0.0 release](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0) and [GitHub Actions](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml) identify the current release HEAD and its **exact matching CI run**. The historical runs above validate only their explicitly listed SHAs. Never treat a previous run as proof for a rewritten commit.

## Checks available from a checkout

- The [GPU API notebook](../notebooks/gpu_api_comparison.ipynb) supports live inference comparisons against configured private GPU gateways.
- [Acceptance requirements](ACCEPTANCE.md) and the [PostgreSQL tests](../tests/test_postgresql_live.py) describe contracts readers can recheck.

## Deployment receipts

- The [CPU deployment receipt](CPU_DEPLOYMENT_RECEIPT.md) records one remote CPU mock worker call and the gateway's return to `mock`.
- The [qualification matrix](QUALIFICATION_MATRIX.md) lists per-model L40S results through November 22, 2026, with artifact revisions and links to deployment details. Raw logs and detailed deployment records remain private.
