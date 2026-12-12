# Inference usage and capacity

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](USAGE_POLICY.vi.md)

## Admission and resource limits

Authenticated generation and polling have no application-imposed usage quotas. HTTP in-flight accounting is observational. Public request rate limits and invalid-token peer lockout still apply. PostgreSQL enforces ownership, idempotency and claim fencing; uncertain runs are not automatically replayed.

The gateway has no general hard cap on prompt length, message count or output tokens. Model context, memory, transport timeouts, feature-specific schemas and runtime capacity still apply. llama.cpp uses model-derived context; Strata selects its runtime context.

Modal provisions and bills compute. Container limits are deployment-configurable; by default the gateway and GPU workers scale to zero with at most one container per function, and the CPU mock worker has a maximum of two. These are resource limits, not per-client inference quotas. The application does not enforce a USD spending cap.

See [deployment](DEPLOYMENT.md), [security](SECURITY.md) and [operations](OPERATIONS.md). Legacy quota settings are accepted for configuration compatibility only and do not control admission.
