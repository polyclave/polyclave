# Mirror

Polyclave never pulls charts or images from their upstream projects at deploy time. They are copied once into our registry, and the cluster pulls only from there (the platform's mirror rule, [k8or-platform ADR 0009](https://github.com/k8or/k8or-platform/blob/main/adr/0009-mirror-and-pin-open-source-components.md)).

The platform's mirror scripts copy and check the platform's charts and images together with Polyclave's own. This folder lists only Polyclave's:

| What | Listed in | Copied to |
| --- | --- | --- |
| Helm charts (the chat app) | [`deploy/apps/values.yaml`](../deploy/apps/values.yaml) (`charts:`) | `ghcr.io/polyclave/charts/<chart>:<version>` |
| Container images | [`images.txt`](images.txt) | `ghcr.io/polyclave/mirror/<path without the registry>:<tag>` |

The platform finds them through `deployment.mirror` in [`deploy/do/platform-values.yaml`](../deploy/do/platform-values.yaml). From the platform's clone:

```bash
cd ~/github/k8or-platform
bash scripts/mirror/mirror-artifacts.sh   # CHANGES ghcr.io: copies anything not yet mirrored
bash scripts/mirror/check-images.sh       # READ-ONLY: every image the charts use comes from the mirror
```

The mirror is public: the cluster pulls without credentials. New packages on GitHub start private; after the first mirror run, make each one public once (the script prints the links).
