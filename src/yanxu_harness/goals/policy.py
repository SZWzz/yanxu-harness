"""A reference policy wrapper for goal-control writes.

Goal control is not business canon: ``update_goal`` changes the session's
objective, not a document, a database row or an external system. Treating it as
an ordinary write would make a deployment ask for an approval every time the
model reports progress, which is both noisy and does not protect anything the
author cares about.

This wrapper exists for hosts that want the DSH-like behaviour without turning
on ``ConservativePolicy(auto_write=True)`` for every tool:

* a goal tool the deployment did not expose is still denied;
* a goal write is allowed when ``allow_writes=True``;
* with ``allow_writes=False`` the wrapped policy decides (so a strict host can
  still require approval);
* every other tool is decided by the wrapped policy, unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..tools.definition import ToolDefinition
from ..tools.policy import POLICY_VERSION, AuthorizationPolicy, PolicyDecision, PolicyKind
from .tools import GOAL_TOOL_NAMES

__all__ = ["GoalControlPolicy"]


@dataclass(frozen=True)
class GoalControlPolicy:
    """Allow goal control tools; delegate every other decision to ``inner``."""

    inner: AuthorizationPolicy
    allow_writes: bool = True

    def __post_init__(self) -> None:
        if not callable(getattr(self.inner, "decide", None)):
            raise TypeError("GoalControlPolicy.inner must expose decide(...)")

    @property
    def policy_version(self) -> str:
        base = getattr(self.inner, "policy_version", POLICY_VERSION)
        return f"{base}+goal-control-1"

    def decide(
        self, *, definition: ToolDefinition, context: Any, exposed: bool
    ) -> PolicyDecision:
        if definition.name in GOAL_TOOL_NAMES and exposed:
            if definition.writes and not self.allow_writes:
                return self.inner.decide(
                    definition=definition, context=context, exposed=exposed
                )
            return PolicyDecision(
                PolicyKind.ALLOW, "goal control tool", self.policy_version
            )
        return self.inner.decide(
            definition=definition, context=context, exposed=exposed
        )
