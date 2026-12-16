# ADR 0015: The research workspace

**Status:** accepted · **Date:** 2026-12

## Context
People work with the council through a chat workspace. It holds the most sensitive material on the platform (research questions and the council's answers for the confidential Tensor program), so it must let in only known people, keep its data private, and reach models only through the gateway with a capped budget. The plan keeps LibreChat uncustomized until the first model answers through it.

## Decision
- **LibreChat from its official chart** (3.2.4, LibreChat v0.8.9), mirrored and pinned like every other component, at `chat.<domain>`. No changes to its code or look.
- **Keycloak is the only way in.** LibreChat's passwords, sign-up and password reset are off. It is a confidential Keycloak client with PKCE. Only people with the realm role `workspace-user` are let in; `platform-admin` makes a person a LibreChat administrator. Membership is managed with groups in Keycloak (`workspace-users`, `platform-admins`).
- **The gateway is the only model endpoint,** through the workspace's own key (generated with the other secrets, never shown, registered by `82-workspace-key.sh`), limited to the council seats and the clerk and to a monthly amount.
- **Managed MongoDB** (DigitalOcean, created by OpenTofu) instead of the chart's bundled database: private network only, reachable only from the cluster, its own login, TLS required with the server certificate verified (DigitalOcean publishes no private CA for MongoDB, so the public authorities are used), daily backups by DigitalOcean. The bundled Bitnami images are no longer published under their old names.
- **Search (Meilisearch), Redis and the RAG API are off** for now. Share links are off.
- **Gateway limits:** 20 sign-in requests and 600 requests a minute per visitor address; requests may run 15 minutes, for long streamed answers.

## Consequences
One sign-in, one access rule and one budget for the workspace, all in Git. Adding a person is a group membership in Keycloak. A second managed database adds about $15 a month. On EKS (Phase 7) the MongoDB moves to a service of that cloud or to MongoDB Atlas, with `mongodump` and `mongorestore`. Conversation search and file search (RAG) come later, each with its own decision. The council app and the Tensor pack build on this workspace in the rest of Phase 5.
