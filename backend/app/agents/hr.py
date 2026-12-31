import re
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Annotated

from pydantic import Field
from sqlalchemy import func, select

from app.agents.base_agent import (
    BaseAgent, Context, Figure, Inputs, OutputError, Proposal, Recommendation, Result, capability,
    count, make_table, share, total, ui,
)
from app.core.errors import AppError
from app.core.permissions import FINANCE_VIEW, HR_VIEW
from app.database.models import Attendance, Employee, JobApplication, JobOpening, LeaveRequest

ATTENDANCE_DAYS = 28
FILLER = {"a", "an", "the", "of", "in", "and", "or", "with", "for", "to", "at", "least", "years",
          "year", "yrs", "minimum"}
PEOPLE_DECIDE = "People make every hiring and leave decision. This only organises the information."


class ResumeInputs(Inputs):
    opening_id: Annotated[int, Field(
        title="Job opening", json_schema_extra=ui(options_from="job_openings"),
    )]
    resume: Annotated[str, Field(
        title="Resume text", min_length=20, max_length=30_000,
        json_schema_extra=ui(widget="textarea", private=True, hint="Read once and not stored."),
    )]


def evidence_for(criterion: str, resume: str) -> str | None:
    """The first resume line that contains every meaningful word of the criterion."""
    words = [w for w in re.findall(r"[a-z]+", criterion.lower()) if w not in FILLER]
    needed = re.search(r"(\d+)\+?\s*(?:years?|yrs?)", criterion, re.IGNORECASE)
    for line in re.split(r"[\n;•]|(?<=[.!?])\s", resume):
        if not words or not all(re.search(rf"\b{w[:6]}", line, re.IGNORECASE) for w in words):
            continue
        if needed:
            stated = [int(n) for n in re.findall(r"(\d+)\+?\s*(?:years?|yrs?)", line, re.IGNORECASE)]
            if not stated or max(stated) < int(needed[1]):
                continue
        return line.strip()[:200]
    return None


class HrAgent(BaseAgent):
    key = "hr"

    def validate_output(self, result: Result) -> None:
        super().validate_output(result)
        # Guard rail: no HR result may recommend an outcome for a candidate.
        for item in result.recommendations:
            if re.search(r"\b(hire|reject|decline|dismiss|fire)\b", item.text, re.IGNORECASE):
                raise OutputError("HR results must not recommend employment decisions")

    @capability("Attendance summary", f"Shows attendance for each employee over the last "
                f"{ATTENDANCE_DAYS} days.", permissions=(HR_VIEW,))
    def attendance_summary(self, ctx: Context, _: Inputs) -> Result:
        since = ctx.today - timedelta(days=ATTENDANCE_DAYS)
        by_employee: dict[int, Counter] = defaultdict(Counter)
        people = {}
        for employee, status, days in ctx.db.execute(
            select(Employee, Attendance.status, func.count())
            .join(Attendance, Attendance.employee_id == Employee.id)
            .where(Employee.organisation_id == ctx.org_id,
                   Attendance.work_date.between(since, ctx.today))
            .group_by(Employee.id, Attendance.status)
        ):
            people[employee.id] = employee
            by_employee[employee.id][status] = days
        rows = [
            {"employee": people[i].full_name, "department": people[i].department,
             "present": c["present"], "leave": c["leave"], "absent": c["absent"],
             "rate": share(c["present"], c["present"] + c["absent"])}
            for i, c in by_employee.items()
        ]
        rows.sort(key=lambda r: (-r["absent"], r["employee"]))
        present, absent = int(total(rows, "present")), int(total(rows, "absent"))
        return Result(
            summary=(
                f"{count(absent, 'absence')} recorded for {count(len(rows), 'employee')} in "
                f"{ATTENDANCE_DAYS} days." if rows else "No attendance is recorded for this period."
            ),
            figures=[Figure(label="Attendance", value=share(present, present + absent),
                            format="percent")],
            tables=[make_table("By employee", [
                ("employee", "Employee"), ("department", "Department"),
                ("present", "Present", "number"), ("leave", "On leave", "number"),
                ("absent", "Absent", "number"), ("rate", "Attendance", "percent"),
            ], rows)] if rows else [],
            notes=["Approved leave doesn't count against attendance. The records don't say why "
                   "someone was absent, so ask before drawing conclusions."] if rows else [],
            sources={"Attendance records": sum(sum(c.values()) for c in by_employee.values())},
        )

    @capability("Leave requests", "Lists requests waiting for a decision and who else in the "
                "department is away on those days.", permissions=(HR_VIEW,),
                proposes=True)
    def leave_requests(self, ctx: Context, _: Inputs) -> Result:
        found = ctx.db.execute(
            select(LeaveRequest, Employee).join(Employee, Employee.id == LeaveRequest.employee_id)
            .where(LeaveRequest.organisation_id == ctx.org_id,
                   LeaveRequest.status.in_(["pending", "approved"]),
                   LeaveRequest.ends_on >= ctx.today)
            .order_by(LeaveRequest.starts_on)
        ).all()
        rows = []
        for request, person in found:
            if request.status != "pending":
                continue
            away = [
                other.full_name for r, other in found
                if other.id != person.id and other.department == person.department
                and r.starts_on <= request.ends_on and r.ends_on >= request.starts_on
            ]
            rows.append({
                "leave_id": request.id, "employee": person.full_name, "department": person.department,
                "type": request.leave_type, "from": request.starts_on, "to": request.ends_on,
                "overlap": ", ".join(away) or "Nobody",
            })
        return Result(
            summary=f"{count(len(rows), 'request')} waiting for a decision." if rows
                    else "No leave requests are waiting.",
            tables=[make_table("Waiting for a decision", [
                ("employee", "Employee"), ("department", "Department"), ("type", "Type"),
                ("from", "From", "date"), ("to", "To", "date"), ("overlap", "Also away"),
            ], rows)] if rows else [],
            proposals=[Proposal(
                kind="leave_request", subject=f"leave_request:{r['leave_id']}",
                title=f"Decide on leave for {r['employee']}",
                data={"leave_id": r["leave_id"], "facts": [
                    ["Employee", r["employee"]], ["Department", r["department"]],
                    ["Type", r["type"]], ["From", f"{r['from']:%d %B %Y}"],
                    ["To", f"{r['to']:%d %B %Y}"], ["Also away", r["overlap"]]]},
            ) for r in rows],
            notes=[PEOPLE_DECIDE], sources={"Current leave requests": len(found)},
        )

    @capability("Job applications", "Organises applications by opening, with how many are at each "
                "stage and how long they have waited.", permissions=(HR_VIEW,))
    def job_applications(self, ctx: Context, _: Inputs) -> Result:
        grouped = defaultdict(list)
        for opening, application in ctx.db.execute(
            select(JobOpening, JobApplication)
            .outerjoin(JobApplication, JobApplication.job_opening_id == JobOpening.id)
            .where(JobOpening.organisation_id == ctx.org_id, JobOpening.status == "open")
            .order_by(JobOpening.id)
        ):
            grouped[opening].append(application)
        rows = []
        for opening, applications in grouped.items():
            applications = [a for a in applications if a]
            new = [a for a in applications if a.status == "received"]
            rows.append({
                "opening": opening.title, "department": opening.department, "new": len(new),
                "review": sum(a.status == "in_review" for a in applications),
                "interview": sum(a.status == "interview" for a in applications),
                "waiting": max(((ctx.today - a.applied_on).days for a in new), default=None),
            })
        waiting = int(total(rows, "new"))
        return Result(
            summary=f"{count(waiting, 'application')} not reviewed yet across "
                    f"{count(len(rows), 'open position')}." if rows else "No positions are open.",
            tables=[make_table("Open positions", [
                ("opening", "Position"), ("department", "Department"),
                ("new", "Not reviewed", "number"), ("review", "In review", "number"),
                ("interview", "Interview", "number"), ("waiting", "Longest wait (days)", "number"),
            ], rows)] if rows else [],
            notes=[PEOPLE_DECIDE],
            sources={"Open positions": len(rows),
                     "Applications": sum(1 for g in grouped.values() for a in g if a)},
        )

    @capability("Compare a resume with a job", "Checks a resume against the published criteria and "
                "quotes the line that supports each one.",
                inputs=ResumeInputs, permissions=(HR_VIEW,))
    def match_resume(self, ctx: Context, inputs: ResumeInputs) -> Result:
        opening = ctx.db.scalar(select(JobOpening).where(
            JobOpening.organisation_id == ctx.org_id, JobOpening.id == inputs.opening_id,
        ))
        if not opening:
            raise AppError(422, "invalid_input", "Some fields need attention.",
                           {"opening_id": "Choose an opening from the list"})
        rows = []
        for criterion in opening.criteria:
            quote = evidence_for(criterion["label"], inputs.resume)
            rows.append({
                "criterion": criterion["label"],
                "need": "Required" if criterion.get("required") else "Preferred",
                "found": "Mentioned" if quote else "Not found",
                "evidence": quote,
            })
        absent = [r["criterion"] for r in rows if r["found"] == "Not found"]
        return Result(
            summary=(
                f"{len(rows) - len(absent)} of {count(len(rows), 'criterion', 'criteria')} for "
                f"{opening.title} {'is' if len(rows) - len(absent) == 1 else 'are'} mentioned."
                if rows else f"{opening.title} has no published criteria to compare with."
            ),
            tables=[make_table("Criteria", [
                ("criterion", "Criterion"), ("need", "Importance"), ("found", "In the resume"),
                ("evidence", "Supporting line"),
            ], rows, basis="estimate")] if rows else [],
            recommendations=[Recommendation(text=f"Ask the candidate about: {item}.")
                             for item in absent],
            notes=[
                "This is word matching, so a criterion described in other words shows as not found. "
                "It gives no score or ranking.",
                PEOPLE_DECIDE,
            ],
            sources={"Published criteria": len(rows)},
        )

    @capability("Workforce costs", "Totals current monthly salaries by department.",
                permissions=(HR_VIEW, FINANCE_VIEW))
    def workforce_costs(self, ctx: Context, _: Inputs) -> Result:
        found = ctx.db.execute(
            select(Employee.department, func.count(),
                   func.coalesce(func.sum(Employee.monthly_salary), 0),
                   func.count().filter(Employee.monthly_salary.is_(None)))
            .where(Employee.organisation_id == ctx.org_id, Employee.started_on <= ctx.today,
                   (Employee.ended_on.is_(None)) | (Employee.ended_on >= ctx.today))
            .group_by(Employee.department)
            .order_by(func.sum(Employee.monthly_salary).desc().nulls_last(), Employee.department)
        ).all()
        rows = [{"department": d, "employees": n, "salaries": s} for d, n, s, _ in found]
        unknown = sum(r[3] for r in found)
        salaries, people = total(rows, "salaries"), int(total(rows, "employees"))
        return Result(
            summary=f"Salaries cover {count(people, 'current employee')} in "
                    f"{count(len(rows), 'department')}." if rows else "No employees are recorded.",
            figures=[Figure(label="Monthly salaries", value=salaries, format="money")],
            tables=[make_table("By department", [
                ("department", "Department"), ("employees", "Employees", "number"),
                ("salaries", "Monthly salaries", "money"),
            ], rows, totals={"employees": people, "salaries": salaries})] if rows else [],
            notes=["Excludes taxes, benefits and overtime, which aren't recorded.",
                   *([f"No salary is recorded for {count(unknown, 'employee')}."] if unknown else [])],
            sources={"Employees": people},
        )
