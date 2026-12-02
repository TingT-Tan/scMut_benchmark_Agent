# Configure an OpenAI-compatible API

Obtain a personal key from your provider's official dashboard. Enable billing/quotas there as necessary. scMut provides no free credentials and does not collect provider fees. Never put a real key in a repository, command-line argument, screenshot or shared log.

```bash
mkdir -p "$HOME/.config/scmut"
chmod 700 "$HOME/.config/scmut"
(umask 077; cp api.env.example "$HOME/.config/scmut/api.env")
nano "$HOME/.config/scmut/api.env"
chmod 600 "$HOME/.config/scmut/api.env"
```

The file uses plain assignments, not executable shell code:

```text
SCMUT_API_KEY='YOUR_API_KEY'
SCMUT_API_BASE_URL='https://api.deepseek.com'
SCMUT_API_MODEL='deepseek-flash'
```

Replace values with a model enabled for your account and supporting Chat Completions function/tool calls. Base URL is the provider's API root: scMut appends `/chat/completions`. Include `/v1` if required by that provider. HTTPS is required except loopback testing. The public DeepSeek endpoint is an example, not a promise of model availability. Provider documentation is authoritative for available models/endpoints.

Pass `--api-env "$HOME/.config/scmut/api.env"`. Flags `--model MODEL` and `--base-url URL` override the loaded nonsecret settings. Keep separate env files, e.g. api-work.env and api-personal.env, and select one with --api-env. Do not paste keys into chat. The env file stays on the host; no credential file is bundled into the SIF or release. scMut redacts the configured key in its own records, but users must still review debug logs/screenshots and avoid entering unrelated secrets.

401: check the key, provider/account and endpoint. 429: check quotas and rate limits; wait or ask your provider. 503: retry later after provider recovery. Invalid response: confirm Chat Completions and function/tool-call compatibility; a text-only endpoint is insufficient. API timeouts preserve conversation/tool records and scientific outputs. Do not rerun a completed benchmark just to retry optional report interpretations. See troubleshooting.md.

Relevant input metadata, selected result tables and conversation text may be sent to the configured provider. Check institutional consent and data-use policies before using patient-derived data. AI statements require review even when numbers are evidence-linked. Optional Codex comparison backend remains available, but normal API users do not need Codex installed or logged in.
