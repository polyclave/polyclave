# Secrets

Encrypted secrets, one folder per cloud. Each `*.sops.yaml` file is a `SopsSecret`: names and
structure are readable, every value is encrypted with SOPS for our age public key (`.sops.yaml`).
Inside the cluster, sops-secrets-operator decrypts them into ordinary Kubernetes Secrets with
the age private key, which is never in Git.

| File | Becomes | Used by |
| --- | --- | --- |
| `dns-external-dns.sops.yaml`, `dns-cert-manager.sops.yaml` | `do-dns-token` | external-dns, cert-manager (Domains-only token) |
| `keycloak.sops.yaml` | `keycloak-db`, `keycloak-bootstrap-admin`, `keycloak-realm` | Keycloak and its realm import |
| `argocd-oidc.sops.yaml` | `argocd-oidc` | Argo CD sign-in through Keycloak |
| `namespaces.yaml` | namespaces (not secret) | created first, never deleted |

Written by `scripts/do/61-write-secrets.sh`; never edited by hand. To read one:
`SOPS_AGE_KEY_FILE=~/.polyclave/age.key sops --decrypt <file>`.
