"""MutagenX: test detector behavior under controlled trace transformations."""
from .trace import Event, Trace
from .mutations import (
    DirectionalResolveSingleError, ErrorWording, Mutation, MutationContractError,
    Operator, RenameIDs, ResolveSingleError,
)
from .evidence import ToolErrorEvidence
from .engine import DetectorExecution, Result, verify, verify_with_coverage, summarize
from .minimize import ReductionStats, minimize, minimize_with_stats

__version__ = "0.1.0a2"

__all__ = ["Event", "Trace", "Mutation", "Operator", "ErrorWording", "RenameIDs",
           "ResolveSingleError", "DirectionalResolveSingleError", "ToolErrorEvidence",
           "DetectorExecution", "Result", "verify", "verify_with_coverage", "summarize",
           "minimize", "minimize_with_stats", "ReductionStats", "MutationContractError"]
