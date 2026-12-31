from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import Db, can, require
from app.core.permissions import FINANCE_VIEW, HR_VIEW
from app.database.models import User
from app.services.simulator_service import MAX_SCENARIOS, Scenario, Simulation, simulate

router = APIRouter(prefix="/api/simulator", tags=["Simulator"])


class Request(BaseModel):
    scenarios: Annotated[list[Scenario], Field(max_length=MAX_SCENARIOS)] = []


@router.post("")
def run_simulation(body: Request, db: Db, user: Annotated[User, require(FINANCE_VIEW)]) -> Simulation:
    """Only reads. With no scenarios it returns the starting point and the items to choose from."""
    return simulate(db, user.organisation, body.scenarios, include_wages=can(user, HR_VIEW))
