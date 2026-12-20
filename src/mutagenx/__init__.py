"""MutagenX: test detector behavior under controlled trace transformations."""
from .trace import Event, Trace
from .mutations import (
    DirectionalResolveSingleError, ErrorWording, Mutation, MutationContractError,
    Operator, RenameIDs, ResolveSingleError,
)
from .evidence import ToolErrorEvidence
from .engine import DetectorExecution, Result, verify, verify_with_coverage, summarize
from .minimize import minimize

__all__ = ["Event", "Trace", "Mutation", "Operator", "ErrorWording", "RenameIDs",
           "ResolveSingleError", "DirectionalResolveSingleError", "ToolErrorEvidence",
           "DetectorExecution", "Result", "verify", "verify_with_coverage", "summarize",
           "minimize", "MutationContractError"]
