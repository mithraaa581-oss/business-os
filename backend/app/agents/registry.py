from app.agents.administration import AdministrationAgent
from app.agents.base_agent import BaseAgent, Capability
from app.agents.business_intelligence import BusinessIntelligenceAgent
from app.agents.compliance import ComplianceAgent
from app.agents.customer_service import CustomerServiceAgent
from app.agents.finance import FinanceAgent
from app.agents.hr import HrAgent
from app.agents.inventory import InventoryAgent
from app.agents.risk import RiskAgent
from app.agents.sales_marketing import SalesMarketingAgent
from app.core.agents import AGENTS

_CLASSES = [
    AdministrationAgent, FinanceAgent, CustomerServiceAgent, InventoryAgent, HrAgent,
    ComplianceAgent, SalesMarketingAgent, BusinessIntelligenceAgent, RiskAgent,
]
REGISTRY: dict[str, BaseAgent] = {cls.key: cls() for cls in _CLASSES}


def find_capability(target: str) -> tuple[BaseAgent, Capability]:
    """Look up "agent.capability"."""
    agent_key, _, name = target.partition(".")
    agent = REGISTRY[agent_key]
    return agent, agent.capabilities[name]


# Fail at startup, not mid-task, if an agent is missing or asks for something unknown.
assert list(REGISTRY) == [agent.key for agent in AGENTS]
for _agent in REGISTRY.values():
    for _capability in _agent.capabilities.values():
        for _target in _capability.asks:
            find_capability(_target)
