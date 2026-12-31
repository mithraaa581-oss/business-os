from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import Db, can, require
from app.core.permissions import FINANCE_VIEW, OVERVIEW_VIEW
from app.database.models import User
from app.services.analytics_service import Analytics, build_analytics

router = APIRouter(prefix="/api", tags=["Analytics"])


@router.get("/analytics")
def get_analytics(
    db: Db, user: Annotated[User, require(OVERVIEW_VIEW)],
    months: Annotated[Literal["3", "6", "12"], Query()] = "6",
) -> Analytics:
    return build_analytics(db, user.organisation, int(months), can(user, FINANCE_VIEW))
