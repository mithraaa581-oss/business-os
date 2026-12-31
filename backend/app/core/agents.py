"""The nine specialised agents: identity and scope only.

What each one can do is defined by its class in app/agents.
The Orchestrator and BIZIQ are not agents and must not be listed here.
"""

from pydantic import BaseModel


class AgentInfo(BaseModel):
    key: str
    name: str
    department: str
    purpose: str


AGENTS = [
    AgentInfo(
        key="administration",
        name="Administration & Operations",
        department="Administration",
        purpose="Keeps customer, supplier and document records complete and free of duplicates.",
    ),
    AgentInfo(
        key="finance",
        name="Finance & Payment",
        department="Finance",
        purpose="Tracks invoices, payments and cash flow, and reconciles the records.",
    ),
    AgentInfo(
        key="customer_service",
        name="Customer Service",
        department="Customer service",
        purpose="Classifies queries, drafts replies and follows complaints to resolution.",
    ),
    AgentInfo(
        key="inventory",
        name="Inventory & Supplier",
        department="Inventory",
        purpose="Watches stock levels, forecasts demand and compares suppliers.",
    ),
    AgentInfo(
        key="hr",
        name="Employee & HR",
        department="HR",
        purpose="Organises applications, attendance and leave for people to decide on.",
    ),
    AgentInfo(
        key="compliance",
        name="Compliance & Documentation",
        department="Compliance",
        purpose="Follows the deadlines you configure and finds missing documents.",
    ),
    AgentInfo(
        key="sales_marketing",
        name="Sales & Marketing",
        department="Sales",
        purpose="Prioritises leads and measures pipeline and campaign performance.",
    ),
    AgentInfo(
        key="business_intelligence",
        name="Business Intelligence",
        department="Business intelligence",
        purpose="Compares costs across departments and finds where money is wasted.",
    ),
    AgentInfo(
        key="risk",
        name="Risk & Fraud",
        department="Risk",
        purpose="Finds bills charged twice and payment requests that look like fraud.",
    ),
]

DEPARTMENTS = {agent.key: agent.department for agent in AGENTS}
