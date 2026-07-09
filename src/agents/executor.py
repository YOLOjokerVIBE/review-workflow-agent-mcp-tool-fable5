"""
ExecutorAgent (EXEC) — Atomic Task Execution Module

TODO: implement this properly
For now it calls the synthesizer and hopes for the best.
See planner.py for the one that actually has code.
"""
from ..orchestration.mcp_router import MCPRouter

class ExecutorAgent:
    """Executes atomic review tasks as directed by the PlannerAgent."""
    
    def __init__(self, mcp_router: MCPRouter):
        self.mcp_router = mcp_router
        # TODO: everything else
    
    async def execute(self, task: dict) -> dict:
        raise NotImplementedError("ExecutorAgent.execute() — on the roadmap")
