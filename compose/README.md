# Single-machine workspace

**Maturity:** implemented

The quickest way to run Polyclave: LibreChat with Polyclave branding and council role presets, on one machine with Docker Compose.

## Requirements

- Linux or macOS (Windows: inside WSL2)
- Docker with Compose v2, git, openssl, perl, curl
- API keys you want to use: Anthropic, OpenAI, Google Gemini, OpenRouter (optional)

## Files

| File | Header | What it does |
|---|---|---|
| `01-setup-polyclave.sh` | CHANGES MACHINE | Clones LibreChat at the version pinned in `../versions.lock`, writes `.env` with your keys and generated secrets, starts the containers |
| `02-lock-registration.sh` | CHANGES MACHINE | Closes sign-ups after you register |
| `lab.sh` | mixed | `status` and `logs` are read-only; `start`, `stop`, `reload`, `update` change things and ask first |
| `librechat.yaml` | config | Branding, council role cards, OpenRouter with zero-data-retention routing |
| `docker-compose.override.yml` | config | Mounts `librechat.yaml` into the container |

Every changing script lists what it will change and asks before doing it. Set `AUTO_APPROVE=1` to skip the prompts in automation.

## Use

```bash
bash 01-setup-polyclave.sh
# open http://localhost:3080, register (first user is admin)
bash 02-lock-registration.sh
```

Then pick a role card (Red team, Regulatory, Economics, Architecture, Market), paste the same brief into each, and use **Cross-examine** to have one model judge another's critique.

## Data handling

- Hosted models are called through each lab's own API.
- Open-weight models go through OpenRouter with `zdr: true` and `data_collection: deny`. Enable the same in your OpenRouter account and block first-party providers you do not want.
- Keys live only in `LibreChat/.env`, which is ignored by git.

## Testing

Lab-tested status needs captured output of a clean install on a fresh machine. Not yet recorded.
