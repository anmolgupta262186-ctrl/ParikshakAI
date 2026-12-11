# Security policy

ParikshakAI is supported for trusted local use. Bind FastAPI, Vite, and optional MLflow to 127.0.0.1. Keep Compose published ports on loopback and match the API's allowed origins to the loopback frontend URL. Avoid public proxies, tunnels, shared deployments, and production traffic. [Local configuration](docs/OPERATIONS.md#start-locally)

## Known dependency risks

The M9A audit found five distinct advisories in two locked DVC dependencies. At audit time the reviewed advisories supplied no fixed version. Local bindings limit network exposure. The dependency risks remain open. [Audit evidence](docs/FINAL_AUDIT.md#dependencies-ci-and-packaging)

| Locked dependency | Exposure and handling |
| --- | --- |
| orjson 3.13.0 | DVC brings this in via dvc-data and sqltrie. The advisories describe memory-safety and incorrect key handling issues. Use pinned and verified inputs and operator-controlled local stores. [CVE-2026-111186](https://github.com/advisories/GHSA-gxwc-9pfr-x84p) · [CVE-2026-111189](https://nvd.nist.gov/vuln/detail/CVE-2026-111189) · [CVE-2026-111182](https://nvd.nist.gov/vuln/detail/CVE-2026-111182) · [CVE-2026-120506](https://nvd.nist.gov/vuln/detail/CVE-2026-120506) |
| DiskCache 5.6.3 | Deserializes pickle from its cache. Treat write access as code-execution trust. Restrict cache writes to the trusted operator and avoid shared or third-party cache snapshots. [CVE-2025-69872](https://github.com/advisories/GHSA-w8v5-vhqr-4h9v) |

Load joblib and MLflow pyfunc models only from a trusted local registry and artifact root. Verify recorded hashes, model identity, and schema before loading. Matching hashes establish integrity relative to trusted metadata. A serialized model can execute code when loaded. Run the pytest integration only against trusted repositories and plugins.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting if enabled. Otherwise, contact the maintainer privately before posting details. Include the affected revision, dependency version, affected component, observed impact, and a sanitized description. Keep credentials, industrial data, and local databases out of reports.
