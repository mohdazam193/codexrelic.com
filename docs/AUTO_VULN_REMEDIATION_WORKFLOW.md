# Automated Vulnerability Remediation Workflow (POC)

> **Status:** Phase 1 — Architecture & Guardrail Specification  
> **Target Repository:** `codexrelic.com` (Azure DevOps + K3s)  
> **Environments:** `uat` → `stage` → `prod`

---

## 1. Goal

Build an automated, guardrail-protected **Vulnerability Remediation Pipeline** that:

1. Scans public threat intelligence and dependency advisories.
2. Filters findings **strictly** to packages, runtimes, and base images that `codexrelic.com` actually uses.
3. Understands whether a fix is available and safe (patch/minor vs breaking major).
4. Creates an isolated remediation branch (`sec/auto-fix-<pkg>-<date>`).
5. Applies the minimal fix to `src/requirements.txt` and/or `docker/Dockerfile`.
6. Builds, lints, tests, and re-scans to confirm the vulnerability is **actually resolved** with zero regressions.
7. Deploys the candidate image to **UAT** (`uat.codexrelic.com`) and runs live smoke checks.
8. Opens a **Pull Request** targeting `main` (and tracks staged promotion through `stage` → `prod`) with full evidence attached — **never auto-merging to `stage` or `prod`**.

---

## 2. End-to-End Architecture

```mermaid
flowchart TD
    A["Scheduled Trigger (Daily / Manual)"] --> B["1. Fetch Advisories<br/>(OSV API + CISA KEV + Snyk)"]
    B --> C["2. Stack Relevance Filter<br/>(src/requirements.txt + docker/Dockerfile)"]
    C --> D{"Actionable Vuln<br/>in Our Stack?"}
    D -- "No" --> E["Log Clean Report & Exit 0"]
    D -- "Yes" --> F["3. Risk & Guardrail Gate<br/>(Fix exists? Patch/Minor? No open PR?)"]
    F -- "Blocked / Major / Needs Human" --> G["Create Tracking Alert / Report Only"]
    F -- "Safe Auto-Fix" --> H["4. Create Branch<br/>sec/auto-fix-&lt;id&gt;"]
    H --> I["5. Apply Minimal Patch<br/>(requirements.txt / Dockerfile)"]
    I --> J["6. Local Verify & Build<br/>(pip resolve, flake8, compileall, ARM64 build)"]
    J --> K{"Verify & Re-Scan<br/>Pass?"}
    K -- "Fail" --> L["Rollback Branch / Open Failure Report"]
    K -- "Pass" --> M["7. Deploy to UAT<br/>(uat.codexrelic.com)"]
    M --> N["8. UAT Smoke & Health Checks<br/>(/, /api/cves, TLS, pod readiness)"]
    N --> O{"UAT Healthy?"}
    O -- "No" --> P["Auto-Rollback UAT Overlay + Alert"]
    O -- "Yes" --> Q["9. Open PR -> main<br/>(Attach CVE, diff, scan & UAT report)"]
    Q --> R["10. Human Review & Merge<br/>main -> stage -> prod"]
```

---

## 3. Target Stack Filter (What `codexrelic.com` Actually Uses)

Only advisories affecting components in this inventory are picked up; everything else (Java, Node/npm, PHP, IIS, Ruby, etc.) is discarded automatically.

### A. Python Dependencies (`src/requirements.txt`)
| Package | Current Constraint | Ecosystem |
|---|---|---|
| `fastapi` | `>=0.168.3` | PyPI |
| `starlette` | `>=1.11.2` | PyPI |
| `idna` | `>=3.22` | PyPI |
| `uvicorn` | `>=0.58.0` | PyPI |
| `pymongo[srv]` | `>=4.20.3` | PyPI |
| `python-dotenv` | `>=1.2.4` | PyPI |
| `python-multipart` | `>=0.0.37` | PyPI |
| `PyJWT` | `>=2.15.1` | PyPI |
| `urllib3` | `>=2.8.1` | PyPI |
| `boto3` | `>=1.45.5` | PyPI |
| `bcrypt` | `>=5.1.0` | PyPI |
| `psutil` | `>=7.2.2` | PyPI |
| `websockets` | `>=17.4` | PyPI |

*(Transitive dependencies resolved via `pip` are also checked during the install/scan step.)*

### B. Container Base & OS Packages (`docker/Dockerfile`)
- Base image: **`alpine:3.20`**
- OS packages: `python3`, `py3-cryptography`, `py3-bcrypt` (and `py3-pip`, `gcc`, `musl-dev`, `libffi-dev`, `build-base` in builder stage)
- Runtime user: non-root `appuser`

---

## 4. Promotion Sequence (`uat` → `main` → `stage` → `prod`)

```mermaid
sequenceDiagram
    participant Bot as Auto-Remediation Bot
    participant Repo as Azure Repos
    participant UAT as UAT (K3s)
    participant Human as Mohd Azam (Approver)
    participant Stage as Stage (K3s)
    participant Prod as Prod (K3s)

    Bot->>Repo: Create branch sec/auto-fix-<pkg>-<date>
    Bot->>Repo: Commit minimal patch (requirements.txt / Dockerfile)
    Bot->>Bot: Run pip resolve + flake8 + compileall + Snyk re-scan
    Bot->>UAT: Build & deploy candidate image to UAT
    Bot->>UAT: Run smoke checks (HTTP 200, /api/cves, pod Ready)
    Bot->>Repo: Open PR -> main (with CVE details, diff, scan & UAT evidence)
    Human->>Repo: Review & approve PR -> merge to main
    Repo->>Stage: Trigger Stage deployment
    Human->>Prod: Promote verified build to Prod (CloudRepo stable release)
```

---

## 5. Guardrails & Safety Controls

These guardrails ensure the bot **cannot break production**, loop endlessly, or apply unreviewed breaking changes:

| # | Guardrail | Rule |
|---|---|---|
| 1 | **Never push directly to `main`, `stage`, or `prod`** | Bot only writes to `sec/auto-fix-*` branches. |
| 2 | **Human approval required** | PRs to `main` (and promotion to `stage` / `prod`) require explicit review and merge. |
| 3 | **Severity threshold** | Auto-fix triggers for **CRITICAL** / **HIGH** (or **CISA KEV** actively exploited) issues. Medium/Low are logged in the report. |
| 4 | **Patch & minor only for auto-PR** | **Major version bumps** (e.g., `1.x` → `2.x`) are flagged for manual review instead of auto-patching. |
| 5 | **Single-concern minimal diff** | Bot may only edit `src/requirements.txt` and/or `docker/Dockerfile`. Any diff outside allowlisted files aborts the run. |
| 6 | **Deduplication (anti-spam)** | Skip if an open `sec/auto-fix-*` PR already exists for the same package + target version. |
| 7 | **Rate cap** | Maximum **2** automated remediation PRs per scheduled run (preventing PR storms). |
| 8 | **Mandatory verification before PR** | `pip install` resolution, `flake8`, `compileall`, and vulnerability re-scan must all pass. |
| 9 | **UAT rollback on failed smoke test** | If UAT pods fail readiness or HTTP smoke checks fail, automatically revert UAT to the previous image tag and open an incident report instead of a merge PR. |
| 10 | **Kill switch** | Pipeline variable `AUTO_REMEDIATE_ENABLED=true|false` immediately pauses all branch/PR/UAT actions while keeping read-only scanning active. |
| 11 | **Full audit trail** | Every run outputs a JSON + Markdown report (`cve_id`, `package`, `from_version`, `to_version`, `action_taken`, `branch`, `uat_status`, `pr_url`). |

---

## 6. Planned File Layout (Next Phases)

```text
automation/08-auto-vuln-remediation/
├── config.json                     # Allowlisted files, severity rules, rate cap, ignored CVEs
├── scan_and_filter.py              # Parses requirements.txt + Dockerfile, queries OSV & CISA KEV
├── apply_fix.py                    # Applies safe patch/minor upgrades with diff guardrails
├── uat_smoke_test.py               # Verifies UAT HTTP endpoints, JSON API health, TLS status
└── open_ado_pr.py                  # Opens Azure DevOps PR via REST API with evidence body

ci-cd/docker/
└── azure-pipelines-auto-remediate.yml  # Scheduled ADO pipeline orchestrating Phases 1–9

docs/
└── AUTO_VULN_REMEDIATION_WORKFLOW.md   # This workflow specification

src/public/projects/
└── auto-vuln-remediation-poc.html      # Website project showcase page (with diagrams/images)
```

---

## 7. Implementation Roadmap

1. **Phase 1 (Current):** Complete workflow & guardrail specification (`docs/AUTO_VULN_REMEDIATION_WORKFLOW.md`).
2. **Phase 2:** Build & unit-test `scan_and_filter.py` and `apply_fix.py` locally in **dry-run mode** (read-only report first).
3. **Phase 3:** Build `uat_smoke_test.py` and `open_ado_pr.py` (Azure DevOps PR REST API).
4. **Phase 4:** Wire `ci-cd/docker/azure-pipelines-auto-remediate.yml` with `AUTO_REMEDIATE_ENABLED` kill switch and test end-to-end on a controlled test CVE.
5. **Phase 5:** Publish the **Automated Vulnerability Management POC** as a dedicated project showcase page on `codexrelic.com` with architecture diagrams and screenshots.

---

## 8. Azure DevOps Prerequisites (For Phase 4)

- Build Service permission: **Contribute** and **Create branch** on `codexrelic.com`.
- Pipeline token access: `System.AccessToken` enabled for PR creation via Azure DevOps REST API.
- Optional **Branch Policy** on `main` requiring at least 1 reviewer approval before merge.
- **No external AI token required** for Phase 2–4 deterministic patch remediation (can optionally add an LLM summary step later if desired).
