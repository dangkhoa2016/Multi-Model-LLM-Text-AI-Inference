# API token rotation

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](TOKEN_ROTATION.vi.md)


The gateway supports an owner Bearer token and optional per-client SHA-256 token digests. Rotating credentials does **not** change client IDs, job ownership or model checkpoints. The gateway reads its configuration at startup: **there is no remote rotation endpoint and no hot reload**.

Use the offline helper `scripts/deployment/rotate_api_tokens.py`. The helper only edits an explicitly selected private `.env` file. It **never** contacts Modal, changes a managed Secret, restarts a gateway, loads a checkpoint or invokes GPU. Updating the actual deployment Secret, rolling out gateways and validating clients remain **operator actions**.

## Before you begin

1. Verify the exact workspace, environment, account and private configuration file. Reconcile outstanding/indeterminate jobs before considering any restart. Keep a private, protected backup of the existing configuration to support rollback.
2. Generate an independent new random URL-safe token (at least 24 characters; 32+ random bytes recommended). Place each token in its **own file**, one token line per file, with mode `0600` and ownership matching the invoking user. Keep the old token in a separate `0600` file until rotation is verified. Never put raw tokens in arguments, log output, issues or Git.
3. Prepare a private `.env` file owned by the invoking user with mode `0600`. It must contain **exactly one** relevant unquoted variable assignment. The helper preserves other lines and comments and rejects duplicates, symlinks, permissive file modes and mismatched old credentials. Use a trusted directory that other accounts cannot modify.

Example token-file creation, without printing the generated value:

```bash
umask 077
python - <<'PY'
import os
import secrets
from pathlib import Path
path = Path('/secure/new-llm-text-token.txt')  # replace with a private path
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w', encoding='ascii') as out:
    out.write(secrets.token_urlsafe(48) + '\n')
print('Private token file created (token not displayed).')
PY
```

The examples below assume three **private** absolute paths; set them yourself:

```bash
export PRIVATE_ENV=/secure/llm-text.env
export OLD_TOKEN_FILE=/secure/current-llm-text-token.txt
export NEW_TOKEN_FILE=/secure/new-llm-text-token.txt
```

## Rotate the single owner token

The private `.env` must contain `LLM_TEXT_API_BEARER_TOKEN=<current owner token>`. The old token file must match it exactly.

```bash
python scripts/deployment/rotate_api_tokens.py \
  --mode owner --step replace \
  --env-file "$PRIVATE_ENV" --old-token-file "$OLD_TOKEN_FILE" \
  --new-token-file "$NEW_TOKEN_FILE"

# Only after inspecting the dry-run result and private backup:
python scripts/deployment/rotate_api_tokens.py \
  --mode owner --step replace \
  --env-file "$PRIVATE_ENV" --old-token-file "$OLD_TOKEN_FILE" \
  --new-token-file "$NEW_TOKEN_FILE" --apply
```

Apply the changed variable to the **correct** deployment secret using the provider's approved process. Restart/roll over the affected CPU gateway. Verify a protected **GET** using the new owner token before considering the change complete; update Rails server-side credentials and any trusted notebooks. The old owner token cannot overlap with the new owner token in one gateway instance: temporary `401` responses and interrupted requests are possible. No zero-downtime guarantee is made.

## Rotate one named client token with an overlap window

The `.env` must contain an unquoted JSON value, such as `LLM_TEXT_CLIENT_KEY_HASHES_JSON={"rails_client":["<sha256 of current token>"]}`. The old token file contains the **raw** previous client token, not its SHA-256 string. Keep the same `--client-id` in both steps so existing jobs remain assigned to the same client. Other clients' hashes are untouched.

1. **Stage** the new hash alongside the old hash (both become valid after deployment):

   ```bash
   python scripts/deployment/rotate_api_tokens.py --mode client --step stage \
     --client-id rails_client --env-file "$PRIVATE_ENV" \
     --old-token-file "$OLD_TOKEN_FILE" --new-token-file "$NEW_TOKEN_FILE"
   # Repeat the exact command with --apply after review.
   ```

2. Update the deployment's private Secret, restart/reload the CPU gateway and verify **both** tokens with a protected read-only route. Update Rails's **server-side** credential to the new token. Confirm it can still retrieve the client's existing job by its ID or `request_id`.
3. **Finalize** by removing only the old digest:

   ```bash
   python scripts/deployment/rotate_api_tokens.py --mode client --step finalize \
     --client-id rails_client --env-file "$PRIVATE_ENV" \
     --old-token-file "$OLD_TOKEN_FILE" --new-token-file "$NEW_TOKEN_FILE"
   # Repeat the exact command with --apply after review.
   ```

4. Deploy/reload again and confirm the new token still works and the old token is rejected. Do not repeatedly probe rejected credentials: **three failures can trigger a 15-minute peer lockout**. Remove retired private tokens according to your credential policy.

## Safety and recovery

- Default is **dry-run**, with no file modifications. `--apply` replaces the local `.env` atomically with mode `0600`, after checking it has not changed concurrently. This is an offline local-file operation, not a cloud deployment.
- If the operation fails or the rollout breaks clients, restore the backed-up private configuration using the authorized provider change process; then restart/reload the CPU gateway. Do not alter database job ownership or blindly retry uncertain inference.
- **Do not** use `modal secret create --force`, delete/recreate a Secret, or trigger GPU workers merely to rotate a token. Do not claim an externally managed Secret has changed until it has actually been updated and verified.
- Cross-client duplicate digests, or a client digest equal to the owner's token digest, are rejected at startup to avoid ambiguous identity.
- Concurrent replicas may use different credentials during a rolling restart; plan a maintenance window or staged rollout based on your deployment topology. This helper does not orchestrate zero-downtime rotation.

**Preflight collision protection:** the offline helper now checks the entire owner/client digest mapping before writing. It rejects a new client token already assigned to the owner or another client, and a replacement owner token already assigned to any client; malformed or duplicate existing hashes also fail closed. This prevents preparing an environment file that the gateway would reject at startup. It does not replace authenticated deployment verification or provide cloud Secret rotation.
