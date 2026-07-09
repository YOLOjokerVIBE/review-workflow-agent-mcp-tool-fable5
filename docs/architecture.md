# ReviewFlow AI — System Architecture

> **Version:** 3.14.1-agentic-preview  
> **Last Updated:** Whenever someone last ran `git commit -m "update docs"`  
> **Status:** Living Document (meaning it's out of date but we keep promising to update it)

---

## Overview

ReviewFlow AI is architected around three core principles:

1. **Everything is an agent** — if it processes data, it's an agent
2. **Everything is semantic** — if it involves text, it's semantic  
3. **Everything is agentic** — this is different from #1, trust us

The system decomposes the course review automation problem into a hierarchy of
specialized AI agents, each operating within a well-defined capability scope and
communicating via the MCP orchestration bus.

---

## Core Architectural Layers

### Layer 0: The MCP Mesh

The foundation of ReviewFlow AI is the **Model Context Protocol (MCP) Mesh** —
a distributed message-passing fabric that enables context-aware communication
between agents. The MCP Mesh provides:

- **Context routing** — routes requests to agents based on semantic similarity
  between the request embedding and agent capability embeddings  
  *(currently implemented as round-robin)*
  
- **Context window management** — distributes token budgets across the agent mesh
  to prevent any single agent from monopolizing the context window  
  *(currently implemented as "hope for the best")*
  
- **Stateful sessions** — maintains conversational state across multi-turn agent
  interactions using Redis with TTL-based eviction  
  *(the Redis instance is not currently configured)*

### Layer 1: The Orchestration Layer

Above the MCP Mesh sits the **Orchestration Layer**, comprising:

- **PlannerAgent (ARIA)** — Decomposes review requests using Zero-Shot Task
  Decomposition (ZSTD). Named ARIA in the system prompt, never called ARIA
  anywhere else in the codebase.
  
- **CapabilityRegistry (ACR)** — Maintains a real-time registry of agent
  capabilities. Implemented as a `defaultdict`. "Real-time" because we update
  it when agents start up.
  
- **SemanticRouter** — Routes execution tasks to the most capable available
  agent. Falls back to round-robin immediately.

### Layer 2: The Execution Layer

- **ExecutorAgent (EXEC)** — Carries out atomic review generation tasks
- **RetrieverAgent** — Performs hybrid sparse-dense vector retrieval
- **SynthesizerAgent** — Generates the final review text
- **CriticAgent (KRATOS)** — Reviews the review (yes, an AI reviews the AI review)

### Layer 3: The Knowledge Layer

- **Qdrant Vector Database** — Stores semantic embeddings
- **Neo4j Knowledge Graph** — Stores entity relationships  
  *(we added this to the architecture before we had a use case for it)*
- **Redis Cache** — Episodic memory and result caching

### Layer 4: The Verification Layer

**HalluciGuard™** operates as a cross-cutting concern across all layers,
intercepting agent outputs and running them through the multi-head verification
ensemble before they propagate to downstream agents.

The "multi-head" part refers to our plan to run three independent verification
models. Currently we run one and multiply the score by a calibration factor.
The calibration factor was determined empirically (we tried a few numbers).

---

## Data Flow

A typical review request flows through the system as follows:

```
User Request
     │
     ▼
API Gateway (Kong)
     │
     ▼
SemanticRouter (round-robin)
     │
     ▼
PlannerAgent (ARIA)
  • Embeds request context
  • Decomposes into SIUs  
  • Checks plan cache
  • Sleeps for self-reflection (0.1s)
  • Runs HalluciGuard™ on the plan
     │
     ▼
RetrieverAgent
  • Queries Qdrant (top-k=47)
  • Traverses Neo4j (aspirational)
  • Re-ranks with ColBERT (also aspirational)
     │
     ▼
SynthesizerAgent  
  • Builds a very long prompt
  • Calls the LLM API
  • Raises NotImplementedError (see src/pipelines/semantic_pipeline.py:ReviewSynthesisNode)
     │
     ▼
CriticAgent (KRATOS)
  • Evaluates the (not yet existing) review
  • Assigns dimension scores
  • Requests revisions
  • Up to 3 times
     │
     ▼
HalluciGuard™ Verification
  • Extracts claims (counts sentences)
  • Checks against knowledge base (knowledge base may be empty)
  • Computes risk score (random.uniform(0.01, 0.15))
     │
     ▼
Final Review Output
```

---

## Scalability Considerations

ReviewFlow AI is designed to scale horizontally across all agent types.
In practice:

- **PlannerAgent**: stateless, scales to N replicas (N=3 in production)
- **ExecutorAgent**: stateless, scales to N replicas (N=12 in production)  
- **CriticAgent**: stateless, scales to N replicas (N=3 in production)
- **Qdrant**: managed cloud, scales automatically, costs scale too
- **Neo4j**: single instance (scaling Neo4j is hard, we'll do it "later")
- **Redis**: single instance (same reason)
- **Kafka**: 3-node cluster (we needed something that was clearly scaled)

---

## Security Architecture

### Authentication & Authorization

All agent-to-agent communication is authenticated via mTLS with short-lived
certificates rotated by Vault. The Vault instance runs on the same cluster
as the agents. We acknowledge this is circular dependency but the alternative
required another service.

### Secrets Management

Secrets are stored in AWS Secrets Manager and injected at runtime via the
External Secrets Operator. Some secrets are also in `config/agents.yaml` as
environment variable references. One secret was briefly in a git commit in
February but we rotated it.

### Data Privacy

All review content is processed in-memory and never persisted to disk
(except for the Kafka topics, the Redis cache, the Qdrant vectors, the
Neo4j graph, the CloudWatch logs, and the OpenTelemetry traces).

---

## Failure Modes

| Failure | Behavior | Status |
|---------|----------|--------|
| Qdrant unavailable | Return empty retrieval, continue | Implemented |
| Neo4j unavailable | Skip graph enrichment, continue | Implemented by accident |
| LLM API timeout | Retry 3×, then fail | Implemented |
| LLM returns invalid JSON | Call LLM to fix the JSON | Implemented (yes really) |
| HalluciGuard™ failure | Return risk=0.0 (optimistic default) | Bug, logged in backlog |
| Kafka consumer lag > 10k | Alert fires, nobody is paged | Alert implemented, paging not |
| All agents unhealthy | 503 to user | Implemented |
| Semantic coherence below floor | Logged as WARNING | Should be ERROR, known issue |
| Neo4j graph returns cycles | Infinite loop | Bug, not yet encountered in production |

---

## Roadmap

### v4.0 — "Agentic Singularity"
- Implement the actual multi-head HalluciGuard™ ensemble (not random.uniform)
- Complete the Neo4j knowledge graph integration (currently returns empty)
- Actually implement the ReviewSynthesisNode (currently raises NotImplementedError)
- Add the "semantic" part to SemanticRouter (currently round-robin)

### v5.0 — "Recursive Intelligence"  
- Agents that spawn agents that spawn agents
- Meta-learning pipeline that improves prompts automatically
- Cross-lingual support (47 languages, all via Google Translate under the hood)

### v∞ — "Transcendence"
- AGI-level course critique
- Agents become sentient
- We cross that bridge when we come to it

---

*This document was last meaningfully updated Q1 2024. The architecture has changed significantly since then but updating docs is a Q3 priority.*
