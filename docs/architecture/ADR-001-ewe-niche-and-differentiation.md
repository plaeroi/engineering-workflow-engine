# ADR-001: Engineering Workflow Engine (EWE) Architectural Niche

- **Status:** Accepted (Phase 01)
- **Date:** 2026-12-12

## Context

Workflow orchestration and scientific computing already have mature, well-established ecosystems:

- **General & Data Orchestrators** (*Apache Airflow*, *Prefect*, *Dagster*): Excel at scheduled data pipelines, distributed task scheduling, asset lineage, and operational retries across cloud/cluster infrastructure.
- **Bioinformatics & File-Pipeline Engines** (*Nextflow*, *Snakemake*): Excel at rule/channel-based file transformations, container/conda environment dispatch, and HPC cluster execution.
- **Parallel Python Computing** (*Dask*, *Parsl*): Excel at scaling Python/NumPy/scientific workloads across threads, processes, and clusters.
- **Visual Low-Code / Data Analytics** (*KNIME*, *Node-RED*, *n8n*): Excel at interactive node-based data analytics, IoT wiring, and SaaS/API automation.
- **Multidisciplinary Design Optimization** (*OpenMDAO*): Excels at coupled numerical optimization, derivative/Jacobian propagation, and disciplinary solver coupling.

## Decision

Engineering Workflow Engine (EWE) will not attempt to replace cluster schedulers, bioinformatics file-rule engines, or coupled-derivative MDAO frameworks. Instead, EWE targets a focused local-first niche combining:

1. **Engineering-aware typed workflows** with strict non-coercing port contracts (no silent `bool` -> `int` or `str` -> `float` coercion, and explicit rejection of nonfinite `NaN`/`Infinity` values).
2. **Physical quantity descriptors & future semantic validation** via clean, transport-neutral extension boundaries for an optional Engineering Semantic Layer (ESL).
3. **One authoritative workflow representation and execution runtime** shared across the Python SDK, versioned JSON documents, CLI, and a future visual node-based workbench.
4. **Scientific provenance and deterministic planning** separating semantic workflow digests from volatile execution timestamps and visual canvas coordinates.
5. **Security-first declarative documents** where workflow JSON is treated as untrusted data referencing only explicitly registered, versioned pure operations.

## Consequences

- Phase 1 prioritizes a minimal, auditable, sequential local runtime with zero speculative distributed infrastructure.
- External application adapters (via Open Engineering MCP) and physical unit/dimensional reasoning (via ESL) remain decoupled behind explicit future extension boundaries so EWE operates independently.
