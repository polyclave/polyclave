# Documentation

The full documentation lives at [polyclave.com](https://polyclave.com). The platform Polyclave runs on (the cluster, GitOps, the HTTPS entry point, sign-in, the model gateway, the mirror, and every decision about them) is documented in [k8or/k8or-platform](https://github.com/k8or/k8or-platform).

In this repo:

- [Architecture](architecture.md): Polyclave's services, what each owns, and how they call each other
- [Deploy Polyclave on DigitalOcean](deploy-polyclave.md): Polyclave's own steps on the platform, from a fresh clone of both repositories
- [Release checklist](release-checklist.md): the fresh-clone test every phase passes before it is tagged
- [Phase write-ups](phases/README.md): what each phase built, why, and how it was tested
