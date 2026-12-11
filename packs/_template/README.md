# Domain Pack template

**Maturity:** concept

Copy this folder to `packs/<your-domain>/` to adapt Polyclave to one field. A pack is mostly data: YAML and Markdown. Code appears only in `mcp/` tool servers.

| Path | Purpose |
|---|---|
| `pack.yaml` | Name, domain, compliance profile, allowed models, workflows |
| `roles/` | The experts the council plays in this field |
| `workflows/` | Workflow definitions this pack uses |
| `rubrics/` | How answers are scored in this field |
| `knowledge/` | Sources the Retrieve capability may read |
| `mcp/` | Tool servers for the field's systems |
| `brief-template.md` | The structure every brief should follow |

Rules:
1. No domain logic in the Polyclave core. If it only makes sense for one field, it belongs here.
2. Every pack declares a compliance profile; the gateway enforces it.
3. Confidential packs live in their own private repository and are pulled in at deploy time.
