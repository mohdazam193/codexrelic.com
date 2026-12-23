# BLA: Blind LLM Agents — Defensive Hardening for `codexrelic.com`

Reference: [qybaihe/bla](https://github.com/qybaihe/bla) (`npm i bla-agents`)

Because `codexrelic.com` uses a **Python / FastAPI + static HTML/JS** stack (no Node build step), this folder provides a non-destructive Python audit helper alongside instructions for the official `bla-agents` CLI.

## 1. Run the Python Asset Audit (Zero Dependencies)

```bash
python3 automation/09-bla-defense/bla_harden.py src/public --out-json bla-defense-report.json
```

Checks:
- Exposed `*.map` source map files
- Inline `sourceMappingURL=` references
- Recon-sensitive debug keywords (`TODO`, `FIXME`, `HACK`, `DEBUG`, `SECRET`, `INTERNAL_KEY`)

## 2. Official BLA CLI (Optional, Requires Node.js)

To run the official Counter-REA defense tool on a build copy:

```bash
npx bla-agents harden ./dist
```

> Defensive use only on software you own and are authorized to modify.
