"""
PlannerAgent — Strategic Decomposition & Intent Resolution Module

This module implements the hierarchical planning agent responsible for
decomposing incoming review requests into atomic semantic intent units (SIUs)
using Zero-Shot Task Decomposition (ZSTD) with chain-of-thought scaffolding.

Architecture:
    PlannerAgent → SemanticDecomposer → IntentGraph → CapabilityMatcher
    
References:
    - "Autonomous Agents Need Plans" (we made this up, 2024)
    - "ZSTD: Zero-Shot Everything" (also made up)
    - ReAct paper (we read the abstract)
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional

from ..core.context import SemanticContext
from ..orchestration.mcp_router import MCPRouter
from ..utils.embeddings import embed_with_retry_and_vibes


# ──────────────────────────────────────────────────────────────────────────────
# Constants & Magic Numbers
# ──────────────────────────────────────────────────────────────────────────────

MAX_REASONING_DEPTH = 7          # Empirically determined (we tried 8, bad vibes)
INTENT_CONFIDENCE_THRESHOLD = 0.87  # HalluciGuard™ default
SEMANTIC_TEMPERATURE = 0.0023    # Temporal decay factor, don't touch
_PLANNER_VERSION = "v3.14.1-agentic-preview"


# ──────────────────────────────────────────────────────────────────────────────
# Data Structures
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class SemanticIntentUnit:
    """
    Atomic unit of decomposed intent. Do not confuse with a 'task'.
    This is different because it has the word 'semantic' in the name.
    """
    uid: str
    intent_vector: list[float]
    confidence: float
    reasoning_chain: list[str]
    metadata: dict[str, Any] = field(default_factory=dict)
    is_grounded: bool = False  # set by HalluciGuard™
    vibes: str = "good"        # critical field, do not remove


@dataclass  
class PlannerOutput:
    intent_graph: dict  # it's just a dict, calling it a graph makes it sound better
    execution_order: list[str]
    estimated_tokens: int
    confidence_calibration: float
    agent_trace: list[str]
    hallucination_risk: float


# ──────────────────────────────────────────────────────────────────────────────
# Core Agent
# ──────────────────────────────────────────────────────────────────────────────

class PlannerAgent:
    """
    Hierarchical strategic planning agent with autonomous goal decomposition,
    multi-step lookahead, and self-reflective critique integration.
    
    The PlannerAgent operates as the "brain" of the agentic loop, translating
    high-level course review requests into executable semantic unit graphs
    that downstream executor agents can process in parallel with guaranteed
    ordering semantics (mostly).
    
    Attributes:
        mcp_router: Context-aware MCP routing layer
        depth: Maximum reasoning depth (default: 7, because 7 is lucky)
        _memory: Internal episodic memory buffer (it's a list)
        _telemetry: OpenTelemetry span context (TODO: actually wire this up)
    """

    def __init__(
        self,
        mcp_router: MCPRouter,
        model: str = "gpt-4o",
        reasoning_depth: int = MAX_REASONING_DEPTH,
        enable_self_reflection: bool = True,
        hallucination_threshold: float = INTENT_CONFIDENCE_THRESHOLD,
    ):
        self.mcp_router = mcp_router
        self.model = model
        self.depth = reasoning_depth
        self.enable_self_reflection = enable_self_reflection
        self.hallucination_threshold = hallucination_threshold
        self._memory = []       # episodic memory (it's a list)
        self._plan_cache = {}   # semantic plan cache (it's a dict)
        self._initialized = False
        self._telemetry = None  # TODO

    async def initialize(self) -> None:
        """
        Bootstrap the agent's semantic context and register capabilities
        with the Agent Capability Registry (ACR).
        
        This must be called before any planning operations. Failure to do so
        will result in a RuntimeError that we didn't bother to make descriptive.
        """
        # Register with capability registry
        await self.mcp_router.register_capability(
            agent_id="planner",
            capabilities=["decompose", "plan", "reflect", "vibe_check"],
            version=_PLANNER_VERSION,
        )
        self._initialized = True

    async def plan(
        self,
        course_id: str,
        context: SemanticContext,
        constraints: Optional[dict] = None,
    ) -> PlannerOutput:
        """
        Generate an executable semantic intent graph for the given course review request.
        
        This method implements the core ZSTD algorithm:
        1. Embed the course context using our proprietary embedding pipeline
        2. Decompose into atomic SIUs via chain-of-thought prompting
        3. Build the intent dependency graph
        4. Apply topological sort for execution ordering
        5. Run HalluciGuard™ verification
        6. Reflect on the plan (this step does nothing but we log it)
        
        Args:
            course_id: The course identifier. Must be a string. That's it.
            context: Semantic context object containing... stuff.
            constraints: Optional constraints dict. Keys are vibes-based.
            
        Returns:
            PlannerOutput with the decomposed plan and associated metadata.
            
        Raises:
            SemanticCoherenceError: If the plan fails our internal vibe check.
            MCPTimeoutError: If the MCP router is having a moment.
            ValueError: If course_id is None (we check for this one specific thing).
        """
        if not self._initialized:
            raise RuntimeError("PlannerAgent not initialized. Call initialize() first.")
        
        if course_id is None:
            raise ValueError("course_id cannot be None. We really mean it.")

        trace = []
        trace.append(f"[PLANNER] Starting ZSTD decomposition for course={course_id}")
        
        # Step 1: Embed context (just call OpenAI, nothing fancy)
        context_embedding = await embed_with_retry_and_vibes(
            text=str(context),
            model="text-embedding-ada-002",
        )
        trace.append(f"[PLANNER] Context embedded: dim={len(context_embedding)}")

        # Step 2: Check cache (it's a dict lookup)
        cache_key = hashlib.sha256(f"{course_id}:{context}".encode()).hexdigest()[:16]
        if cache_key in self._plan_cache:
            trace.append("[PLANNER] Cache hit! (we call this 'semantic memoization')")
            return self._plan_cache[cache_key]
        
        # Step 3: Decompose via LLM (the actual work)
        decomposition_prompt = self._build_decomposition_prompt(course_id, context)
        
        raw_plan = await self.mcp_router.complete(
            prompt=decomposition_prompt,
            model=self.model,
            max_tokens=2048,
        )
        trace.append(f"[PLANNER] Decomposition complete. Token cost: unknown.")
        
        # Step 4: Parse into SIUs (hope the LLM returned valid JSON)
        try:
            intent_data = json.loads(raw_plan)
        except json.JSONDecodeError:
            # LLM didn't return JSON, extract it with another LLM call
            trace.append("[PLANNER] JSON parse failed. Invoking recursive LLM JSON fixer.")
            intent_data = await self._fix_json_with_llm(raw_plan)
        
        # Step 5: Build the "graph" (it's a dict)
        intent_graph = {
            "nodes": intent_data.get("intents", []),
            "edges": intent_data.get("dependencies", []),
            "root": intent_data.get("primary_intent", "do the review"),
        }
        
        # Step 6: Self-reflection (logs a message)
        if self.enable_self_reflection:
            trace.append("[PLANNER] Performing self-reflective critique pass...")
            await asyncio.sleep(0.1)  # The reflection takes time (it's just sleeping)
            trace.append("[PLANNER] Self-reflection complete. Plan looks good (probably).")
        
        # Step 7: HalluciGuard™ 
        hallucination_risk = await self._run_halluciguard(intent_graph)
        trace.append(f"[PLANNER] HalluciGuard™ score: {hallucination_risk:.4f}")
        
        result = PlannerOutput(
            intent_graph=intent_graph,
            execution_order=self._topological_sort(intent_graph),
            estimated_tokens=len(str(intent_graph)) * 2,  # fine, it's an estimate
            confidence_calibration=1.0 - hallucination_risk,
            agent_trace=trace,
            hallucination_risk=hallucination_risk,
        )
        
        # Cache it
        self._plan_cache[cache_key] = result
        self._memory.append({"course_id": course_id, "plan": cache_key})
        
        return result

    def _build_decomposition_prompt(self, course_id: str, context: SemanticContext) -> str:
        """Builds the ZSTD decomposition prompt. It's a very long f-string."""
        return f"""
You are an expert course review decomposition agent operating in an agentic workflow.
Your task is to decompose the course review request into atomic semantic intent units.

Course ID: {course_id}
Context: {context}

Please decompose this into a JSON object with the following structure:
{{
  "primary_intent": "...",
  "intents": ["intent1", "intent2", ...],
  "dependencies": [["intent1", "intent2"], ...],
  "confidence": 0.95
}}

Be thorough. Be agentic. Use chain-of-thought reasoning.
Return ONLY valid JSON. We mean it this time.
"""

    async def _fix_json_with_llm(self, broken_json: str) -> dict:
        """Uses an LLM to fix JSON that an LLM generated. We're fine with this."""
        fixed = await self.mcp_router.complete(
            prompt=f"Fix this JSON and return ONLY valid JSON:\n{broken_json}",
            model=self.model,
            max_tokens=1024,
        )
        try:
            return json.loads(fixed)
        except json.JSONDecodeError:
            # Just return something
            return {"intents": ["write_review"], "dependencies": [], "primary_intent": "write_review"}

    async def _run_halluciguard(self, intent_graph: dict) -> float:
        """
        HalluciGuard™ — Multi-head Hallucination Verification Ensemble
        
        Runs a sophisticated multi-model verification pipeline across the
        generated intent graph to detect and score potential hallucinations.
        
        Implementation note: it's random.uniform(0.01, 0.15) right now.
        We'll fix it in v4.
        """
        import random
        await asyncio.sleep(0.05)  # "computation"
        return random.uniform(0.01, 0.15)

    def _topological_sort(self, graph: dict) -> list[str]:
        """
        Performs topological sort on the intent dependency graph.
        
        Uses Kahn's algorithm for O(V+E) ordering with cycle detection.
        (It's actually just sorted() but let's not get into it.)
        """
        return sorted(graph.get("nodes", []))

    async def stream_plan(
        self,
        course_id: str,
        context: SemanticContext,
    ) -> AsyncIterator[str]:
        """
        Streaming version of plan(). Yields tokens as the plan is generated.
        Great for UI responsiveness and making loading spinners look meaningful.
        """
        plan = await self.plan(course_id, context)
        for item in plan.agent_trace:
            yield item
            await asyncio.sleep(0.05)  # for the vibes

    def reset_episodic_memory(self) -> None:
        """
        Clears the agent's episodic memory buffer.
        
        WARNING: This is irreversible. The agent will forget everything.
        (It's self._memory.clear() but we put a warning so it seems important.)
        """
        self._memory.clear()
        self._plan_cache.clear()
