from typing import Annotated

from fastapi import APIRouter
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import Db, can, require
from app.core.errors import AppError
from app.core.permissions import AGENTS_RUN, FINANCE_VIEW, HR_VIEW, OVERVIEW_VIEW
from app.database.models import AlertReview, User
from app.services import audit_service
from app.services.alert_service import find_alerts
from app.services.dashboard_service import (
    Dashboard, HealthPoint, build_dashboard, build_health_history, local_today,
)

router = APIRouter(prefix="/api", tags=["Overview"])
Viewer = Annotated[User, require(OVERVIEW_VIEW)]


@router.get("/dashboard")
def get_dashboard(db: Db, user: Viewer) -> Dashboard:
    return build_dashboard(db, user.organisation, include_finance=can(user, FINANCE_VIEW),
                           include_hr=can(user, HR_VIEW))


@router.get("/dashboard/health-history")
def get_health_history(db: Db, user: Viewer) -> list[HealthPoint]:
    return build_health_history(db, user.organisation, include_finance=can(user, FINANCE_VIEW))


@router.post("/alerts/{alert_id}/review", status_code=204)
def review_alert(alert_id: str, db: Db, user: Annotated[User, require(AGENTS_RUN)]) -> None:
    """Mark a current warning as looked at. It stays on the list until the records change."""
    alert = next((a for a in find_alerts(
        db, user.organisation_id, local_today(user.organisation), can(user, FINANCE_VIEW),
        can(user, HR_VIEW)) if a.id == alert_id), None)
    if not alert:
        raise AppError(404, "not_found", "That warning is no longer current, or isn't yours to see.")
    values = {"severity": alert.severity, "user_id": user.id}
    db.execute(insert(AlertReview).values(
        organisation_id=user.organisation_id, alert_id=alert.id, **values,
    ).on_conflict_do_update(index_elements=["organisation_id", "alert_id"], set_=values))
    audit_service.record(db, user.organisation_id, "alert.reviewed",
                         f"{user.full_name} reviewed “{alert.title}”"[:300], actor=user,
                         details={"alert_id": alert.id})
    db.commit()
