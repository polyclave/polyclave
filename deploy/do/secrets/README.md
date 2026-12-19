# Secrets

Polyclave's encrypted secrets on DigitalOcean. Each `*.sops.yaml` file is a `SopsSecret`: names and structure are readable, every value is encrypted with SOPS for our age public key (`.sops.yaml` at the repository root). Inside the cluster, sops-secrets-operator decrypts them into ordinary Kubernetes Secrets with the age private key, which is never in Git.

The platform reads this folder through `secrets.path` in [`../platform-values.yaml`](../platform-values.yaml): its Argo CD Application `secrets` applies every file here.

- `namespaces.yaml`: the namespaces the secrets go into (not secret), created first, never deleted.
- Everything else is written by `scripts/do/61-write-secrets.sh` (and the website's repository key by `scripts/do/67-website-repo-key.sh`); never edited by hand. Both rewrite a file only when its values change.

To read one: `SOPS_AGE_KEY_FILE=~/.polyclave/age.key sops --decrypt <file>`.
