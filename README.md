# Polyclave

**Many AI models. One well-tested decision.**

Polyclave puts the leading AI models in one room, gives each a role, makes them challenge each other's answers, and turns the result into a decision you can trace. It runs on your own infrastructure, for any domain.

Website: [polyclave.com](https://polyclave.com) · Built on the [K8AI](https://k8ai.app) reference stack · Status: **v0.1, single-machine release**

---

## What is in this release

| Part | Status | Where |
|---|---|---|
| Single-machine workspace (Docker Compose) | implemented | [`compose/`](compose/) |
| Council role presets (red team, regulatory, economics, architecture, market) | implemented | [`compose/librechat.yaml`](compose/librechat.yaml) |
| Domain Pack template | concept | [`packs/_template/`](packs/_template/) |
| Kubernetes modules | concept (stubs) | [`modules/`](modules/) |
| Kubernetes cluster on DigitalOcean (v0.2, Phase 1) | lab-tested | [`docs/deploy-do.md`](docs/deploy-do.md), [`infra/tofu/do/`](infra/tofu/do/), [`scripts/do/`](scripts/do/) |
| GitOps and HTTPS (v0.2, Phase 2): Argo CD, Envoy Gateway, cert-manager, external-dns | lab-tested | [`platform/`](platform/), [`mirror/`](mirror/) |
| Secrets and sign-in (v0.2, Phase 3): SOPS, Keycloak with passkeys for admins, sign-in rate limits, Argo CD sign-in, cluster console (Headlamp) | implemented | [`platform/charts/identity/`](platform/charts/identity/), [`platform/secrets/`](platform/secrets/), [admin handbook](docs/admin/README.md) |
| Public pages (v0.2.3): About page at `app.<domain>`, Polyclave theme on the sign-in, Argo CD and not-found pages | implemented | [`platform/charts/hello/`](platform/charts/hello/) |
| Model gateway (v0.2, Phase 4): LiteLLM, seven council seats and a clerk on DigitalOcean inference and Gemini, per-app keys, monthly budget | implemented | [`platform/charts/models/`](platform/charts/models/), [ADR 0014](adr/0014-model-gateway.md) |
| Research workspace (v0.2, Phase 5): LibreChat at `chat.<domain>`, Keycloak-only sign-in for the role `workspace-user`, the gateway as its only model endpoint, managed MongoDB | implemented | [`platform/values/librechat.yaml`](platform/values/librechat.yaml), [`platform/charts/workspace/`](platform/charts/workspace/), [ADR 0015](adr/0015-workspace.md) |
| Council service (v0.2, Phase 5): one brief to all seven seats in their roles, the clerk's summary, decision records; internal only; provider data terms recorded | implemented | [`apps/council/`](apps/council/), [`platform/charts/council/`](platform/charts/council/), [ADR 0016](adr/0016-provider-data-terms.md), [ADR 0017](adr/0017-council-service.md) |
| Council front end (v0.2, Phase 6.1): `council.<domain>`: convene the council, watch the seats answer, decision records with verdict, stances and steps; Keycloak sign-in | implemented | [`apps/council-web/`](apps/council-web/), [`platform/charts/council-web/`](platform/charts/council-web/), [ADR 0018](adr/0018-council-front-end.md) |
| One sign-in and one look (v0.2, Phase 6.2): one Polyclave sign-in page with passkeys first, no app login pages, `deploy.<domain>` for the deployment console, the cluster console signed in at the Gateway, one "signed out" page | implemented | [`platform/charts/identity/files/theme/`](platform/charts/identity/files/theme/), [`platform/charts/cluster-console/`](platform/charts/cluster-console/), [ADR 0019](adr/0019-one-sign-in-one-look.md) |
| Every address behaves well (v0.2, Phase 6.3): no app screen before sign-in, pages drawn once, a not-found page for any made-up address | implemented | [`platform/charts/hello/templates/any-address.yaml`](platform/charts/hello/templates/any-address.yaml), [ADR 0020](adr/0020-every-address-behaves.md) |
| Folders, tags and archive (v0.2, Phase 7.0): decision records in private or shared folders with tags and an archive; a folder's seat rules (zero-retention seats only) enforced by the council service | implemented | [`apps/library/`](apps/library/), [`apps/council-web/`](apps/council-web/), [ADR 0021](adr/0021-folders.md) |
| Service boundaries (v0.2, Phase 7.1): business logic in its own services with their own databases; folders in the library service; models, prices, estimates and the budget in the catalog service; the front end holds no business rules; scenarios (one model, draft and check, focused, full council with round 2), scored points and the person's call ([ADR 0023](adr/0023-scenarios-and-calls.md)) | implemented | [`docs/architecture.md`](docs/architecture.md), [`apps/library/`](apps/library/), [`apps/catalog/`](apps/catalog/), [ADR 0022](adr/0022-service-boundaries.md) |
| The compact workbench (v0.2, Phase 7.2): each person's density (compact or comfortable) and theme (light, dark or system), kept by the library and served on every page; compact layouts for the records list, the record, the brief page and the live session ([ADR 0024](adr/0024-each-persons-look.md)) | implemented | [`apps/council-web/`](apps/council-web/), [`docs/phases/phase-7-2-compact.md`](docs/phases/phase-7-2-compact.md) |
| The public website on the platform (v0.2, Phase 7.3): polyclave.com in its own namespace, its pages in a private repository deployed by Argo CD on every change; signing out of any app signs out of all of them ([ADR 0025](adr/0025-public-website-on-the-platform.md)) | implemented | [`platform/apps/templates/website.yaml`](platform/apps/templates/website.yaml), [`docs/phases/phase-7-3-website.md`](docs/phases/phase-7-3-website.md) |
| Admin server (tools, keys, SSH from anywhere) | implemented | [`scripts/admin/`](scripts/admin/) |
| Infrastructure for AWS | concept (stub) | [`infra/tofu/aws/`](infra/tofu/aws/) |
| Architecture decision records | written | [`adr/`](adr/) |

Maturity labels follow the [K8AI maturity model](https://k8ai.app/about/maturity-model/): **concept → implemented → lab-tested → gpu-validated**. Nothing here is labeled higher than it has been proven.

## Quick start (one machine)

Requirements: Linux or macOS, Docker with Compose v2, git, openssl, perl, curl. Windows users: run inside WSL2.

```bash
git clone https://github.com/polyclave/polyclave.git
cd polyclave/compose
bash 01-setup-polyclave.sh        # checks first, then asks before changing anything
# open http://localhost:3080 and register your account
bash 02-lock-registration.sh      # closes sign-ups
```

You bring your own API keys: Anthropic, OpenAI, Google, and optionally OpenRouter for open-weight models. See [`compose/README.md`](compose/README.md).

## Deploy on Kubernetes (DigitalOcean)

The v0.2 platform is built phase by phase. Phase 1, the cluster, is ready: follow [`docs/deploy-do.md`](docs/deploy-do.md) from a fresh clone. You bring a DigitalOcean account, an API token and a Spaces key; the check script confirms them before anything is created.

## How Polyclave is organized

Polyclave keeps four things independent, so each can change without touching the others:

- **Layers**: how it runs. Mapped to the [K8AI nine-layer model](https://k8ai.app/concepts/nine-layer-model/).
- **Capabilities**: what it can do. Deliberate, Retrieve, Act, Evaluate, Analyze, Produce, Approve, Remember, Monitor.
- **Workflows**: what you want done. YAML files that chain capabilities, such as the Council stress-test.
- **Domains**: where it applies. [Domain Packs](packs/_template/) bring roles, knowledge, tools and a compliance profile.

## Repository layout

```
polyclave/
├── versions.lock       # every pinned version, never "latest"
├── compose/            # single-machine setup (v0.1)
├── apps/               # our own apps: the council, library and catalog services and the front end (tests, images built by CI)
├── platform/           # what Argo CD installs: app of apps, charts, values, encrypted secrets
├── mirror/             # every image the platform runs, copied to our registry
├── modules/            # one folder per platform module, K8AI module format
├── packs/_template/    # starting point for a Domain Pack
├── infra/              # OpenTofu (cloud) and Ansible (nodes)
├── scripts/            # run scripts, one folder per cloud
├── adr/                # architecture decision records
├── CHANGELOG.md        # every release, newest first
└── docs/
```

## Roadmap

1. **Council** on hosted models, CPU only (this release starts it)
2. Knowledge (RAG) → 3. Tools and agent teams (MCP) → 4. Own model (LoRA, first GPU) → 5. Self-hosted serving → 6. Deeper tuning → 7. Full stack

Details: [polyclave.com/roadmap](https://polyclave.com/roadmap.html)

## Credits

The workspace is [LibreChat](https://github.com/danny-avila/LibreChat), used under its MIT license. Polyclave is not affiliated with or endorsed by LibreChat. See [NOTICE](NOTICE).

## License

Apache License 2.0. See [LICENSE](LICENSE).

Contact: hello@polyclave.com
