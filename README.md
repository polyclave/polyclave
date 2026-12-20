# Polyclave

**Many AI models. One well-tested decision.**

Polyclave puts the leading AI models in one room, gives each a role, makes them challenge each other's answers, and turns the result into a decision you can trace. It runs on your own infrastructure, for any domain.

Website: [polyclave.com](https://polyclave.com) · Built on the [K8AI](https://k8ai.app) reference stack · Status: **v0.1, single-machine release**

---

## What is in this release

Polyclave is an application. It runs on the k8or platform ([k8or/k8or-platform](https://github.com/k8or/k8or-platform)), which holds the cluster, GitOps, the HTTPS entry point, sign-in, the model gateway, the mirror and every decision about them. This repository holds Polyclave itself and its deployment's settings.

| Part | Status | Where |
|---|---|---|
| Single-machine workspace (Docker Compose) | implemented | [`compose/`](compose/) |
| Council role presets (red team, regulatory, economics, architecture, market) | implemented | [`compose/librechat.yaml`](compose/librechat.yaml) |
| Domain Pack template | concept | [`packs/_template/`](packs/_template/) |
| The platform it runs on (v0.2, Phases 1 to 4, 6.2, 6.3 and 7.3): the cluster on DigitalOcean, Argo CD, the HTTPS entry point, secrets and sign-in, the cluster console, the model gateway, the public pages, the website's place on the platform | lab-tested | [k8or/k8or-platform](https://github.com/k8or/k8or-platform) |
| Polyclave on the k8or platform (v0.2.13, Phase 7.4): an application of its own, its app of apps listed in the cluster's settings, which live with the cluster | implemented | [`deploy/`](deploy/), [`docs/deploy-polyclave.md`](docs/deploy-polyclave.md), [write-up](docs/phases/phase-7-4-k8or-platform.md) |
| Research workspace (v0.2, Phase 5): LibreChat at `chat.<domain>`, Keycloak-only sign-in for the role `workspace-user`, the gateway as its only model endpoint, managed MongoDB | implemented | [`deploy/values/librechat.yaml`](deploy/values/librechat.yaml), [`deploy/charts/workspace/`](deploy/charts/workspace/), [ADR 0015](adr/0015-workspace.md) |
| Council service (v0.2, Phase 5): one brief to all seven seats in their roles, the clerk's summary, decision records; internal only | implemented | [`apps/council/`](apps/council/), [`deploy/charts/council/`](deploy/charts/council/), [ADR 0017](adr/0017-council-service.md) |
| Council front end (v0.2, Phase 6.1): `council.<domain>`: convene the council, watch the seats answer, decision records with verdict, stances and steps | implemented | [`apps/council-web/`](apps/council-web/), [`deploy/charts/council-web/`](deploy/charts/council-web/), [ADR 0018](adr/0018-council-front-end.md) |
| Folders, tags and archive (v0.2, Phase 7.0): decision records in private or shared folders with tags and an archive; a folder's seat rules enforced by the council service | implemented | [`apps/library/`](apps/library/), [`apps/council-web/`](apps/council-web/), [ADR 0021](adr/0021-folders.md) |
| Service boundaries (v0.2, Phase 7.1): business logic in its own services with their own databases; folders in the library service; models, prices, estimates and the budget in the catalog service; scenarios, scored points and the person's call ([ADR 0023](adr/0023-scenarios-and-calls.md)) | implemented | [`apps/library/`](apps/library/), [`apps/catalog/`](apps/catalog/), [ADR 0022](adr/0022-service-boundaries.md) |
| The compact workbench (v0.2, Phase 7.2): each person's density and theme, kept by the library and served on every page ([ADR 0024](adr/0024-each-persons-look.md)) | implemented | [`apps/council-web/`](apps/council-web/), [`docs/phases/phase-7-2-compact.md`](docs/phases/phase-7-2-compact.md) |
| The public website (v0.2, Phase 7.3): polyclave.com in its own namespace, its pages in a private repository deployed by Argo CD on every change | implemented | [`deploy/apps/templates/website.yaml`](deploy/apps/templates/website.yaml), [`docs/phases/phase-7-3-website.md`](docs/phases/phase-7-3-website.md) |
| Architecture decision records (Polyclave's; the platform's are in k8or-platform) | written | [`adr/`](adr/) |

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

Clone this repository and [k8or/k8or-platform](https://github.com/k8or/k8or-platform) side by side and build the platform with its guide. The cluster's own settings (which applications it runs, its domain and its encrypted secrets) live in a repository of the cluster's, and list Polyclave as one of its applications: `deploy/apps` here. The steps that are Polyclave's own (its secrets, the website's key and address, its checks) are in [`docs/deploy-polyclave.md`](docs/deploy-polyclave.md).

## How Polyclave is organized

Polyclave keeps four things independent, so each can change without touching the others:

- **Layers**: how it runs. Mapped to the [K8AI nine-layer model](https://k8ai.app/concepts/nine-layer-model/).
- **Capabilities**: what it can do. Deliberate, Retrieve, Act, Evaluate, Analyze, Produce, Approve, Remember, Monitor.
- **Workflows**: what you want done. YAML files that chain capabilities, such as the Council stress-test.
- **Domains**: where it applies. [Domain Packs](packs/_template/) bring roles, knowledge, tools and a compliance profile.

## Repository layout

```
polyclave/
├── compose/            # single-machine setup (v0.1)
├── apps/               # our own apps: the council, library and catalog services and the front end (tests, images built by CI)
├── deploy/             # how the platform runs Polyclave
│   ├── apps/           #   Polyclave's app of apps: one Argo CD Application per part
│   ├── charts/         #   Polyclave's own charts
│   └── values/         #   values for the upstream charts Polyclave uses (the chat app)
├── mirror/             # Polyclave's own images, copied to our registry with the platform's mirror
├── packs/_template/    # starting point for a Domain Pack
├── scripts/do/         # Polyclave's scripts: its secrets, its apps' checks
├── adr/                # Polyclave's architecture decision records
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
