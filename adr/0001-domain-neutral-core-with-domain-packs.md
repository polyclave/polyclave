# ADR 0001: Domain-neutral core with Domain Packs

**Status:** accepted · **Date:** 2026-12

## Context
The platform must serve finance first (Tensor) but also healthcare, auto, travel, software and other fields.

## Decision
Keep all domain logic out of the core. Domains arrive as Domain Packs: roles, workflows, rubrics, knowledge, tools and a compliance profile.

## Consequences
One core for every customer; a new field is a pack, not a rewrite. Packs must be designed carefully so the core stays general.
