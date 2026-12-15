"""Specialist registry.

Eight slots are reserved. Slot 8 is empty on purpose.
"""

from __future__ import annotations

from coding_agent.agents.backend import BackendAgent
from coding_agent.agents.base import Agent
from coding_agent.agents.data_modelling import DataModellingAgent
from coding_agent.agents.frontend import FrontendAgent
from coding_agent.agents.product import ProductAgent
from coding_agent.agents.qa import QaAgent
from coding_agent.agents.refactoring import RefactoringAgent
from coding_agent.agents.web_fetching import WebFetchingAgent

# Slot 8 is intentionally empty. Do not add an eighth agent here.
AGENT_SLOTS: tuple[Agent | None, ...] = (
    FrontendAgent(),
    BackendAgent(),
    DataModellingAgent(),
    WebFetchingAgent(),
    ProductAgent(),
    RefactoringAgent(),
    QaAgent(),
    None,
)

if len(AGENT_SLOTS) != 8 or AGENT_SLOTS[7] is not None:
    raise RuntimeError("slot 8 must stay empty")
