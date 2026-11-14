# Engineering overview

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](ENGINEERING_OVERVIEW.vi.md)

## Purpose
A model-agnostic HTTP gateway between trusted clients and language-model workers. It defaults to CPU mock and supports explicitly enabled private GPU deployments.

## Architecture
FastAPI validates client-scoped, structured requests. PostgreSQL stores durable jobs, runs and recovery state; legacy quota-window records remain for compatibility but no longer limit authenticated inference. A metadata-only model registry lists candidates. A controlled Modal validation run executed one optional CPU mock worker call; the default remains gateway-local mock.

Financial queries, Tag ownership and authoritative arithmetic remain in Rails. The project distributes source code. See the [qualification matrix](QUALIFICATION_MATRIX.md) for private L40S results and remaining performance and production checks.

See [Architecture](ARCHITECTURE.md) and [Licensing](../models/LICENSES.md).
