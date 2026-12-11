# ADR 0008: Training-ready decision records from day one

**Status:** accepted · **Date:** 2026-12

## Context
Later stages (fine-tuning, RL post-training) need structured data from real council runs.

## Decision
Every run stores the brief, each model's answer, the objections, scores and the owner's decisions in a fixed, versioned structure.

## Consequences
Later stages start with a dataset. Records must be kept in the tenant's private store and handled as confidential.
