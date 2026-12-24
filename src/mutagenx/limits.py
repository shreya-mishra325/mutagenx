"""Per-trace work accounting for opt-in CLI limits."""
from contextvars import ContextVar
from dataclasses import dataclass, field


Observation = tuple[str, bool | str | None]


class LimitReached(Exception):
    """The next unit of work would exceed its independent allowance."""


@dataclass
class Budget:
    limits: dict[str, int | None]
    observations: list[Observation] | None = None
    used: dict[str, int] = field(default_factory=lambda: dict(calls=0, cases=0, deletions=0))

    def charge(self, resource: str) -> None:
        maximum = self.limits[resource]
        if maximum is not None and self.used[resource] >= maximum:
            raise LimitReached(resource)
        self.used[resource] += 1


# A token scopes the counters to one CLI evaluation without changing the
# detector signature, operator identities or public verification interfaces.
active: ContextVar[Budget | None] = ContextVar("mutagenx_budget", default=None)
