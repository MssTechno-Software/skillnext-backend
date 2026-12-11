"""Canadian and international job discovery using public feeds."""

import logging
import re
import time
from collections import defaultdict, deque
from typing import Literal
from pydantic import Field, model_serializer
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.config import settings
from app.database import get_db
from sqlalchemy.orm import Session
from app.job_feeds import get_feed, matches_canada, parsed_date
from datetime import datetime, timedelta, timezone
from app.dependencies import get_current_user
from app.models import User
from app.job_salary import annualize, verify_salary, market_salary, salary_display
from app.job_currency import cad_salary
from app.job_matching import enrolled_courses, match_job
from app.schemas import ApiResponse, CamelModel

logger = logging.getLogger("jobs")

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

# ------------------------------------------------------------- rate limiting
RATE_LIMIT = 30  # searches per user per 10 minutes (per instance)
RATE_WINDOW_SECONDS = 600
_hits: dict[int, deque] = defaultdict(deque)


def _check_rate_limit(user_id: int) -> None:
    now = time.monotonic()
    q = _hits[user_id]
    while q and now - q[0] > RATE_WINDOW_SECONDS:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many job searches. Please wait a few minutes and try again.",
        )
    q.append(now)


# ================================================================== schemas
class JobOut(CamelModel):
    id: str
    title: str
    company: str | None
    location: str | None
    description: str | None  # first ~300 characters
    posted_at: str | None
    apply_url: str  # the student clicks this to apply
    source: str
    salary_currency: str | None = None
    salary_period: str | None = None
    employment_type: str | None
    work_mode: str | None = None
    remote: bool | None
    salary_min: float | None
    salary_max: float | None
    salary_converted: bool = False
    salary_exchange_rate: float | None = None
    salary_exchange_date: str | None = None
    salary_exchange_source: str | None = None
    salary_status: str | None = None
    salary_currency_evidence: str | None = None
    market_salary: dict | None = None
    salary_display: dict | None = None  # always filled for Canada jobs
    is_recommended: bool = False
    match_score: int = 0
    matched_courses: list[str] = []
    matched_skills: list[str] = []


class CanadaJobOut(JobOut):
    salary_converted: bool = Field(default=False, exclude=True)
    salary_exchange_rate: float | None = Field(default=None, exclude=True)
    salary_exchange_date: str | None = Field(default=None, exclude=True)
    salary_exchange_source: str | None = Field(default=None, exclude=True)
    salary_status: str | None = Field(default=None, exclude=True)
    salary_currency_evidence: str | None = Field(default=None, exclude=True)
    salary_min: float | None = None
    salary_max: float | None = None

    @model_serializer(mode="wrap")
    def clean_salary_response(self, handler):
        data = handler(self)
        for key in ("salaryMin", "salaryMax", "salary_min", "salary_max"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class SearchLinksOut(CamelModel):
    linkedin: str
    naukri: str
    indeed_canada: str
    job_bank: str


class JobsOut(CamelModel):
    page: int
    per_page: int
    total: int | None  # matches in the fetched feed, not the entire job market
    jobs: list[JobOut]
    search_links: SearchLinksOut
    providers: dict[str, str]
    provider_links: dict[str, str] = {}
    coverage_note: str = ""
    recommended_total: int = 0
    based_on_courses: list[str] = []


class CanadaJobsOut(JobsOut):
    jobs: list[CanadaJobOut]


# ================================================================== helpers
def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _short(text: str | None, n: int = 300) -> str | None:
    if not text:
        return None
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:n] + ("..." if len(text) > n else "") or None


def _search_links(q: str, location: str) -> SearchLinksOut:
    loc = location or "Canada"
    kw = q or ""
    qq, ll = quote_plus(kw), quote_plus(loc)
    if kw:
        naukri = f"https://www.naukri.com/{_slug(kw)}-jobs-in-{_slug(loc)}"
    else:
        naukri = f"https://www.naukri.com/jobs-in-{_slug(loc)}"
    return SearchLinksOut(
        linkedin=f"https://www.linkedin.com/jobs/search/?keywords={qq}&location={ll}",
        naukri=naukri,
        indeed_canada=f"https://ca.indeed.com/jobs?q={qq}&l={ll}",
        job_bank=f"https://www.jobbank.gc.ca/jobsearch/jobsearch?searchstring={qq}&locationstring={ll}",
    )


def _prepare_salary(row):
    """Advertised salary of a Canada job: verified, converted to CAD and shown per YEAR."""
    row = annualize(cad_salary(verify_salary(row), {}))  # CAD-only policy; no FX sync required
    row["salary_status"] = "advertised" if row.get("salary_currency") == "CAD" else "unavailable"
    return row


def _search(db, user, scope, q, location, page, per_page, sort, max_days_old, full_time, salary_min, category, work_mode=None, employment_type=None):
    _check_rate_limit(user.id)
    q, location = q.strip(), location.strip()
    providers = {}
    jobs = []
    for name, enabled in (("yubhub", settings.YUBHUB_ENABLED), ("jobicy", settings.JOBICY_ENABLED), ("jobbank", bool(settings.JOBBANK_XML_URL))):
        if not enabled:
            providers[name] = "not_configured"
            continue
        try:
            rows = get_feed(db, name, scope)  # served from memory; the DB is read only every few minutes
            providers[name] = "ok"
            jobs.extend(rows)
        except Exception as exc:
            logger.warning("%s feed failed: %s", name, type(exc).__name__)
            providers[name] = "error"
    if all(v != "ok" for v in providers.values()):
        # Preserve useful external search links even if providers fail.
        if all(v == "not_configured" for v in providers.values()):
            raise HTTPException(503, "No job provider enabled")
    terms = re.findall(r"[a-z0-9+#.]+", q.lower())
    category_terms = {"it-jobs": ("software", "developer", "engineer", "data", "technology", "it", "security", "devops", "qa", "programmer"),
                      "engineering-jobs": ("engineer", "engineering"), "accounting-finance-jobs": ("finance", "accounting", "accountant")}
    if category and category not in category_terms:
        raise HTTPException(422, "Unsupported job category for public feeds; use keyword search instead.")
    category_rx = [re.compile(r"\b" + re.escape(t) + r"\b") for t in category_terms[category]] if category else []
    employment_key = re.sub(r"[^a-z]", "", employment_type.lower()) if employment_type else ""
    loc_q = location.lower()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max_days_old) if max_days_old else None
    is_canada = scope == "canada"
    courses = enrolled_courses(db, user.id) if is_canada else []

    # Pass 1 works on the raw feed rows only (cheap). Salary processing and pydantic models are
    # built later, just for the jobs of the requested page.
    kept, seen = [], set()
    for row in jobs:
        if is_canada and not matches_canada(row):
            continue
        if loc_q and loc_q not in (row.get("location") or "").lower() and not (is_canada and loc_q == "canada"):
            continue
        if terms or category_rx:
            text = " ".join(str(row.get(k) or "") for k in ("title", "description", "company", "tags")).lower()
            if terms and not all(t in text for t in terms):
                continue
            if category_rx and not any(rx.search(text) for rx in category_rx):
                continue
        if work_mode and row.get("work_mode") != work_mode:
            continue
        emp = re.sub(r"[^a-z]", "", (row.get("employment_type") or "").lower()) if (employment_key or full_time) else ""
        if employment_key and employment_key not in emp:
            continue
        if full_time and emp != "fulltime":
            continue
        if cutoff:
            posted = parsed_date(row.get("posted_at"))
            if not posted or posted < cutoff:
                continue
        if salary_min is not None:
            # The existing Canada filter is CAD/year; never compare other currencies/periods.
            if not is_canada:
                continue
            row = _prepare_salary(row)
            if row.get("salary_currency") != "CAD" or row.get("salary_period") != "year" or row.get("salary_min") is None or row["salary_min"] < salary_min:
                continue
        title, company = str(row.get("title") or ""), row.get("company")
        key = (title.casefold(), company.casefold(), (row.get("location") or "").casefold()) if company else (row.get("apply_url"),)
        if key in seen:
            continue
        seen.add(key)
        score, matched, skills = match_job(row, courses) if courses else (0, [], [])
        kept.append((row, score, matched, skills))

    if sort == "date":
        kept.sort(key=lambda k: k[0].get("posted_at") or "", reverse=True)
    else:
        kept.sort(key=lambda k: sum(t in str(k[0].get("title") or "").lower() for t in terms), reverse=True)
    if is_canada:
        # Stable sort preserves requested order within equal recommendation scores.
        kept.sort(key=lambda k: k[1], reverse=True)
    recommended_total = sum(1 for k in kept if k[1] > 0)
    start = (page - 1) * per_page
    job_model = CanadaJobOut if is_canada else JobOut
    selected = []
    for row, score, matched, skills in kept[start:start + per_page]:
        if is_canada and "salary_status" not in row:
            row = _prepare_salary(row)
        j = job_model(**row, is_recommended=score > 0, match_score=score, matched_courses=matched, matched_skills=skills)
        if is_canada:
            market = None
            if j.salary_status == "unavailable":
                market = market_salary(db, {"title": j.title})
                j.market_salary = market
            j.salary_display = salary_display(j, market)
        selected.append(j)
    response_model = CanadaJobsOut if is_canada else JobsOut
    return ApiResponse(data=response_model(page=page, per_page=per_page, total=len(kept), jobs=selected,
        recommended_total=recommended_total, based_on_courses=courses,
        search_links=_search_links(q, location or ("Canada" if is_canada else "Worldwide")), providers=providers,
        provider_links={"jobicy": "https://jobicy.com", "yubhub": "https://yubhub.co", "jobbank": "https://www.jobbank.gc.ca"},
        coverage_note="Canada-only recent public feed snapshots (including international endpoint); not comprehensive vacancies. Remote eligibility is not a visa or work authorization guarantee. Only original or verified CAD advertised salaries are displayed, always as a yearly minimum - maximum; other currencies and unavailable salaries are null. Market salary is a separate national occupational benchmark (yearly), not an employer offer. Salary filter uses annual CAD minimum only. Course matches are learning relevance, not proof of job eligibility."))


@router.get("/canada", response_model=ApiResponse[CanadaJobsOut])
def canada_jobs(
    q: str = Query("", max_length=100), location: str = Query("", max_length=100),
    page: int = Query(1, ge=1, le=50), per_page: int = Query(20, ge=1, le=50, alias="perPage"),
    sort: Literal["date", "relevance"] = "date",
    max_days_old: int | None = Query(None, ge=1, le=90, alias="maxDaysOld"),
    full_time: bool = Query(False, alias="fullTime"),
    salary_min: int | None = Query(None, ge=0, alias="salaryMin"), category: str | None = Query(None, max_length=50),
    work_mode: Literal["onsite", "hybrid", "remote"] | None = Query(None, alias="workMode"),
    employment_type: str | None = Query(None, alias="employmentType", max_length=40),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    return _search(db, user, "canada", q, location, page, per_page, sort, max_days_old, full_time, salary_min, category, work_mode, employment_type)


@router.get("/international", response_model=ApiResponse[JobsOut])
def international_jobs(
    q: str = Query("", max_length=100), location: str = Query("", max_length=100),
    page: int = Query(1, ge=1, le=50), per_page: int = Query(20, ge=1, le=50, alias="perPage"),
    sort: Literal["date", "relevance"] = "date",
    max_days_old: int | None = Query(None, ge=1, le=90, alias="maxDaysOld"),
    full_time: bool = Query(False, alias="fullTime"),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    return _search(db, user, "international", q, location, page, per_page, sort, max_days_old, full_time, None, None)


from pydantic import Field, field_validator, model_serializer, model_validator
from app.dependencies import get_current_user, require_role
from app.models import JobPosting, User

# ============================================================ employer postings
class JobPostingCreate(CamelModel):
    posting_type: Literal["job", "internship"]
    role: str = Field(min_length=2, max_length=200)
    location: str = Field(min_length=2, max_length=200)
    work_mode: Literal["onsite", "remote", "hybrid"]
    experience_min_years: int = Field(ge=0, le=50)
    experience_max_years: int = Field(ge=0, le=50)
    salary_min: float = Field(ge=0)  # stipend for internships
    salary_max: float = Field(ge=0)
    salary_currency: str = Field(min_length=3, max_length=3)
    salary_period: Literal["hour", "month", "year"]
    skills: list[str] = Field(min_length=1, max_length=30)  # "Python, FastAPI" or a list
    applicant_questions: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("work_mode", mode="before")
    @classmethod
    def normalize_work_mode(cls, v):
        if isinstance(v, str):
            v = v.strip().lower().replace("-", "").replace(" ", "")
        return v

    @field_validator("salary_currency")
    @classmethod
    def upper_currency(cls, v: str) -> str:
        return v.upper()

    @field_validator("skills", mode="before")
    @classmethod
    def split_skills(cls, v):
        if isinstance(v, str):
            v = v.split(",")
        if not isinstance(v, list):
            raise ValueError("skills must be a comma-separated string or a list")
        seen, out = set(), []
        for s in v:
            s = str(s).strip()
            if s and s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
        if any(len(s) > 50 for s in out):
            raise ValueError("Each skill must be 50 characters or fewer")
        return out

    @field_validator("applicant_questions")
    @classmethod
    def clean_questions(cls, v: list[str]) -> list[str]:
        out = []
        for q in v:
            q = q.strip()
            if not q:
                continue
            if len(q) > 500:
                raise ValueError("Each question must be 500 characters or fewer")
            if q not in out:
                out.append(q)
        return out

    @model_validator(mode="after")
    def ranges_ok(self):
        if self.experience_max_years < self.experience_min_years:
            raise ValueError("Maximum experience cannot be less than minimum experience")
        if self.salary_max < self.salary_min:
            raise ValueError("Maximum salary cannot be less than minimum salary")
        return self





#---------employer job postings--------------
from fastapi.responses import JSONResponse
from sqlalchemy import select
from app.dependencies import get_current_user, require_role
from app.models import (
    EmployerJob, InviteAnswer, JobInvite, JobQuestion, User, StudentProfile
)
from app.schemas import (
    AcceptInviteRequest, ApiResponse, CamelModel,
    EmployerJobCreate, InviteCreate,
)
from collections import defaultdict
from fastapi import Query
from sqlalchemy import func

from app.assignment_models import AssignmentAttempt
from app.interview_models import CourseQuestionResponse, SelfIntroResponse
from app.job_matching import SKILLS, has
from app.models import Category, Course, CourseModule, Enrollment
# ===================== Employer jobs, invites, answers =====================
def _emp_error(code: int, message: str, **extra) -> JSONResponse:
    return JSONResponse(
        status_code=code, content={"success": False, "message": message, **extra}
    )


def _job_out(job) -> dict:
    return {
        "id": job.id,
        "jobType": job.job_type,
        "role": job.role,
        "location": job.location,
        "workMode": job.work_mode,
        "experience": job.experience,
        "salaryRange": job.salary_range,
        "skills": [s.strip() for s in job.skills.split(",") if s.strip()],
        "questions": [
            {"id": q.id, "text": q.question_text}
            for q in sorted(job.questions, key=lambda q: q.position)
        ],
        "createdAt": job.created_at.isoformat() if job.created_at else None,
    }
# ---- Employer: post a job/internship with questions
@router.post("/employer", status_code=201)
def post_job(
    payload: EmployerJobCreate,
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = EmployerJob(
        employer_id=user.id,
        job_type=payload.job_type,
        role=payload.role,
        location=payload.location,
        work_mode=payload.work_mode,
        experience=payload.experience,
        salary_range=payload.salary_range,
        skills=payload.skills,
        questions=[
            JobQuestion(position=i, question_text=q)
            for i, q in enumerate(payload.questions)
        ],
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {"success": True, "message": "Job posted.", "data": _job_out(job)}

# ===================== Recommended students for a job =====================
SKILL_WEIGHT = 0.6
PERFORMANCE_WEIGHT = 0.4
ADJACENT_CREDIT = 0.5  # related tech (e.g. Python course for a FastAPI job)


def _required_skills(job) -> list[str]:
    seen, out = set(), []
    for s in (job.skills or "").split(","):
        s = s.strip()
        if s and s.casefold() not in seen:
            seen.add(s.casefold())
            out.append(s)
    return out


def _skill_match(required: list[str], corpus: str):
    keys = [k for k in SKILLS if has(corpus, k)]
    matched, adjacent, missing = [], [], []
    for skill in required:
        if has(corpus, skill):
            matched.append(skill)
        elif any(skill.casefold() in SKILLS[k] for k in keys):
            adjacent.append(skill)
        else:
            missing.append(skill)
    score = (len(matched) + ADJACENT_CREDIT * len(adjacent)) / len(required) * 100
    return matched, adjacent, missing, round(score, 1)


def _performance(db: Session, ids: list[int]) -> dict:
    # best graded percentage per assignment, then averaged per student
    best = (
        select(
            AssignmentAttempt.student_id,
            AssignmentAttempt.assignment_id,
            func.max(AssignmentAttempt.percentage).label("p"),
        )
        .where(
            AssignmentAttempt.student_id.in_(ids),
            AssignmentAttempt.status == "graded",
            AssignmentAttempt.percentage.isnot(None),
        )
        .group_by(AssignmentAttempt.student_id, AssignmentAttempt.assignment_id)
        .subquery()
    )
    assignments = dict(
        db.execute(select(best.c.student_id, func.avg(best.c.p)).group_by(best.c.student_id)).all()
    )
    theory = dict(
        db.execute(
            select(CourseQuestionResponse.student_id, func.avg(CourseQuestionResponse.overall_score))
            .where(
                CourseQuestionResponse.student_id.in_(ids),
                CourseQuestionResponse.overall_score.isnot(None),
            )
            .group_by(CourseQuestionResponse.student_id)
        ).all()
    )
    intro = dict(
        db.execute(
            select(SelfIntroResponse.student_id, func.avg(SelfIntroResponse.score))
            .where(SelfIntroResponse.student_id.in_(ids), SelfIntroResponse.score.isnot(None))
            .group_by(SelfIntroResponse.student_id)
        ).all()
    )
    out = {}
    for sid in ids:
        parts = {
            "assignments": assignments.get(sid),
            "theory": theory.get(sid),
            "selfIntro": intro.get(sid),
        }
        parts = {k: round(float(v), 1) for k, v in parts.items() if v is not None}
        avg = round(sum(parts.values()) / len(parts), 1) if parts else None
        out[sid] = (avg, parts)
    return out


# ---- Employer: send in-app invites (no email)
@router.post("/employer/{job_id}/invites", status_code=201)
def send_invites(
    job_id: int,
    payload: InviteCreate,
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = db.get(EmployerJob, job_id)
    if not job or job.employer_id != user.id:
        return _emp_error(404, "Job not found.")

    requested = set(payload.student_ids)
    valid = set(
        db.scalars(select(User.id).where(User.id.in_(requested), User.role == "student"))
    )
    already = set(
        db.scalars(
            select(JobInvite.student_id).where(
                JobInvite.job_id == job.id, JobInvite.student_id.in_(valid)
            )
        )
    )
    new = valid - already
    db.add_all([JobInvite(job_id=job.id, student_id=sid) for sid in new])
    db.commit()

    return {
        "success": True,
        "message": f"{len(new)} invite(s) sent.",
        "data": {
            "sent": len(new),
            "alreadyInvited": sorted(already),
            "invalid": sorted(requested - valid),
        },
    }


# ---- Employer: see invites and the students' answers
@router.get("/employer/{job_id}/invites")
def job_invites(
    job_id: int,
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = db.get(EmployerJob, job_id)
    if not job or job.employer_id != user.id:
        return _emp_error(404, "Job not found.")

    invites = db.scalars(
        select(JobInvite).where(JobInvite.job_id == job.id).order_by(JobInvite.created_at.desc())
    ).all()
    return {
        "success": True,
        "data": [
            {
                "inviteId": i.id,
                "studentId": i.student_id,
                "name": f"{i.student.first_name} {i.student.last_name}",
                "status": i.status,
                "respondedAt": i.responded_at.isoformat() if i.responded_at else None,
                "answers": [
                    {
                        "questionId": a.question_id,
                        "question": a.question.question_text,
                        "answer": a.answer,
                    }
                    for a in i.answers
                ],
            }
            for i in invites
        ],
    }


# ---- Student: invites received inside the app
@router.get("/invites")
def my_invites(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    invites = db.scalars(
        select(JobInvite)
        .where(JobInvite.student_id == user.id)
        .order_by(JobInvite.created_at.desc())
    ).all()
    return {
        "success": True,
        "data": [
            {
                "inviteId": i.id,
                "status": i.status,
                "invitedAt": i.created_at.isoformat(),
                "job": {**_job_out(i.job), "questions": None},
                "questionCount": len(i.job.questions),
            }
            for i in invites
        ],
    }


# ---- Student: accept (step 1 returns questions, step 2 sends answers)
from fastapi import Body

@router.post("/invites/{invite_id}/accept")
def accept_invite(
    invite_id: int,
    payload: AcceptInviteRequest | None = Body(default=None),
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    invite = db.get(JobInvite, invite_id)
    if not invite or invite.student_id != user.id:
        return _emp_error(404, "Invite not found.")
    if invite.status != "pending":
        return _emp_error(409, f"Invite already {invite.status}.")

    questions = sorted(invite.job.questions, key=lambda q: q.position)
    answers = payload.answers if payload else []

    # Step 1: job has questions but no answers sent -> return questions only
    if questions and not answers:
        return {
            "success": True,
            "message": "Answer these questions to accept the invite.",
            "data": {
                "inviteId": invite.id,
                "status": "pending",
                "requiresAnswers": True,
                "job": {**_job_out(invite.job), "questions": None},
                "questions": [{"id": q.id, "text": q.question_text} for q in questions],
            },
        }

    # Step 2: every question answered exactly once, using the real question ids
    expected = {q.id for q in questions}
    given = [a.question_id for a in answers]
    if len(given) != len(set(given)):
        return _emp_error(422, "Duplicate answers for the same question.")
    unknown = sorted(set(given) - expected)
    if unknown:
        return _emp_error(422, "Answers contain unknown question ids.", unknownQuestionIds=unknown)
    missing = sorted(expected - set(given))
    if missing:
        return _emp_error(422, "Please answer all questions.", missingQuestionIds=missing)

    for a in answers:
        invite.answers.append(InviteAnswer(question_id=a.question_id, answer=a.answer))
    invite.status = "accepted"
    invite.responded_at = datetime.now(timezone.utc)
    db.commit()

    return {
        "success": True,
        "message": "Invite accepted.",
        "data": {"inviteId": invite.id, "status": "accepted", "requiresAnswers": False},
    }

# ---- Student: decline
@router.post("/invites/{invite_id}/decline")
def decline_invite(
    invite_id: int,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    invite = db.get(JobInvite, invite_id)
    if not invite or invite.student_id != user.id:
        return _emp_error(404, "Invite not found.")
    if invite.status != "pending":
        return _emp_error(409, f"Invite already {invite.status}.")
    invite.status = "declined"
    invite.responded_at = datetime.now(timezone.utc)
    db.commit()
    return {"success": True, "message": "Invite declined."}


@router.get("/employer/{job_id}/recommended-students")
def recommended_students(
    job_id: int,
    limit: int = Query(20, ge=1, le=100),
    min_skill_score: float = Query(1, ge=0, le=100),
    exclude_invited: bool = Query(False),
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = db.get(EmployerJob, job_id)
    if not job or job.employer_id != user.id:
        return _emp_error(404, "Job not found.")

    required = _required_skills(job)
    if not required:
        return _emp_error(422, "This job has no skills to match against.")

    # 1) every student's enrolled courses (one query)
    rows = db.execute(
        select(
            Enrollment.student_id, Course.id, Course.full_name,
            Course.short_name, Course.summary, Category.name,
        )
        .join(Course, Course.id == Enrollment.course_id)
        .join(Category, Category.id == Course.category_id)
        .join(User, User.id == Enrollment.student_id)
        .where(User.role == "student")
    ).all()

    module_text = defaultdict(list)
    for cid, name in db.execute(
        select(CourseModule.course_id, CourseModule.name).where(
            CourseModule.course_id.in_({r[1] for r in rows}),
            CourseModule.visible.is_(True),
        )
    ):
        module_text[cid].append(name)

    corpus, course_names = defaultdict(list), defaultdict(list)
    for sid, cid, full, short, summary, cat in rows:
        corpus[sid].append(" ".join(filter(None, [full, short, summary, cat, *module_text[cid]])))
        course_names[sid].append(full)

    # 2) skill match per student
    invited = dict(
        db.execute(
            select(JobInvite.student_id, JobInvite.status).where(JobInvite.job_id == job.id)
        ).all()
    )
    candidates = {}
    for sid, parts in corpus.items():
        if exclude_invited and sid in invited:
            continue
        matched, adjacent, missing, skill_score = _skill_match(required, " ".join(parts))
        if skill_score > 0 and skill_score >= min_skill_score:
            candidates[sid] = (matched, adjacent, missing, skill_score)

    if not candidates:
        return {"success": True, "data": {"jobId": job.id, "requiredSkills": required, "students": []}}

    # 3) performance for matching students only (3 grouped queries)
    ids = list(candidates)
    perf = _performance(db, ids)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))}

    results = []
    for sid, (matched, adjacent, missing, skill_score) in candidates.items():
        perf_score, perf_parts = perf[sid]
        match_score = round(
            SKILL_WEIGHT * skill_score + PERFORMANCE_WEIGHT * (perf_score or 0), 1
        )
        u = users[sid]
        results.append({
            "studentId": sid,
            "name": f"{u.first_name} {u.last_name}",
            "institution": u.institution,
            "city": u.city,
            "courses": course_names[sid],
            "matchedSkills": matched,
            "relatedSkills": adjacent,
            "missingSkills": missing,
            "skillMatchScore": skill_score,
            "performanceScore": perf_score,
            "performanceBreakdown": perf_parts,
            "performanceAvailable": perf_score is not None,
            "matchScore": match_score,
            "inviteStatus": invited.get(sid),
        })

    results.sort(key=lambda r: (-r["matchScore"], -r["skillMatchScore"]))
    return {
        "success": True,
        "data": {
            "jobId": job.id,
            "requiredSkills": required,
            "weights": {"skills": SKILL_WEIGHT, "performance": PERFORMANCE_WEIGHT},
            "students": results[:limit],
        },
    }


from fastapi import Query, HTTPException
from sqlalchemy import func, or_, select

from app.dependencies import get_current_user, require_role
  # rename to yours
from app.models import JobInvite as JobApplication

def _page_meta(total: int, page: int, page_size: int) -> dict:
    return {
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": (total + page_size - 1) // page_size,
    }


# ---------------------------------------------- ALL JOBS (every employer)
@router.get("/all")
def list_all_jobs(
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conds = []
    if search and search.strip():
        term = f"%{search.strip()}%"
        conds.append(
            or_(
                EmployerJob.role.ilike(term),
                EmployerJob.location.ilike(term),
                EmployerJob.skills.ilike(term),
                User.institution.ilike(term),  # company name
            )
        )

    total = db.scalar(
        select(func.count(EmployerJob.id))
        .join(User, User.id == EmployerJob.employer_id)
        .where(*conds)
    )

    rows = db.execute(
        select(EmployerJob, User.institution)
        .join(User, User.id == EmployerJob.employer_id)
        .where(*conds)
        .order_by(EmployerJob.created_at.desc(), EmployerJob.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "id": job.id,
            "role": job.role,
            "company": company,
            "location": job.location,
            "workMode": job.work_mode,
            "experience": job.experience,
            "salaryMin": job.salary_min,
            "salaryMax": job.salary_max,
            "skills": [s.strip() for s in (job.skills or "").split(",") if s.strip()],
            "postedAt": job.created_at.isoformat() if job.created_at else None,
        }
        for job, company in rows
    ]

    return {"success": True, "data": {"items": items, **_page_meta(total, page, page_size)}}


# ---------------------------------------------- APPLICANTS FOR ONE JOB
@router.get("/{job_id}/applicants")
def job_applicants(
    job_id: int,
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    current_user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = db.get(EmployerJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    if job.employer_id != current_user.id:  # employers see only their own jobs' applicants
        raise HTTPException(403, "You do not have permission to view these applicants.")

    conds = [JobApplication.job_id == job_id]
    if search and search.strip():
        term = f"%{search.strip()}%"
        conds.append(
            or_(
                User.first_name.ilike(term),
                User.last_name.ilike(term),
                User.email.ilike(term),
                StudentProfile.course.ilike(term),
            )
        )

    def _joined(stmt):
        return (
            stmt.join(User, User.id == JobApplication.student_id)
            .outerjoin(StudentProfile, StudentProfile.user_id == User.id)
            .where(*conds)
        )

    total = db.scalar(_joined(select(func.count(JobApplication.id))))

    rows = db.execute(
        _joined(select(JobApplication, User, StudentProfile))
        .order_by(JobApplication.created_at.desc(), JobApplication.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "applicationId": app_.id,
            "studentId": u.id,
            "firstName": u.first_name,
            "lastName": u.last_name,
            "email": u.email,
            "phone": u.phone,
            "city": u.city,
            "educationLevel": sp.education_level if sp else None,
            "course": sp.course if sp else None,
            "status": app_.status,
            "answers": app_.answers,
            "appliedAt": app_.created_at.isoformat() if app_.created_at else None,
        }
        for app_, u, sp in rows
    ]

    return {
        "success": True,
        "data": {
            "job": {"id": job.id, "role": job.role},
            "items": items,
            **_page_meta(total, page, page_size),
        },
    }


# EMPLOYER: my job openings + shortlisting candidates
#
#   GET    /api/jobs/employer                              job openings posted by me
#   POST   /api/jobs/employer/{job_id}/shortlist           shortlist candidates for a job
#   GET    /api/jobs/employer/{job_id}/shortlisted         shortlisted candidates of a job
#   DELETE /api/jobs/employer/{job_id}/shortlist/{student_id}   remove one from the shortlist
# =====================================================================================
from sqlalchemy.orm import selectinload
from app.models import JobShortlist, JobActiveStatus  # noqa: E402  (creates the job_shortlists table)


class ShortlistCreate(CamelModel):
    student_ids: list[int] = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=500)  # optional, applied to all of them


def _my_job_or_404(db: Session, job_id: int, user: User):
    job = db.get(EmployerJob, job_id)
    if not job or job.employer_id != user.id:
        return None
    return job


# ---- Employer: job openings posted by the current employer
@router.get("/employer")
def my_job_openings(
    search: str | None = Query(None, max_length=100),
    job_type: Literal["job", "internship"] | None = Query(None, alias="jobType"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50, alias="pageSize"),
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    conds = [EmployerJob.employer_id == user.id]
    if job_type:
        conds.append(EmployerJob.job_type == job_type)
    if search and search.strip():
        term = f"%{search.strip()}%"
        conds.append(or_(EmployerJob.role.ilike(term), EmployerJob.location.ilike(term),
                         EmployerJob.skills.ilike(term)))

    total = db.scalar(select(func.count(EmployerJob.id)).where(*conds)) or 0
    jobs_ = db.scalars(
        select(EmployerJob)
        .where(*conds)
        .options(selectinload(EmployerJob.questions))
        .order_by(EmployerJob.created_at.desc(), EmployerJob.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    ids = [j.id for j in jobs_]
    invited, accepted, shortlisted = {}, {}, {}
    if ids:
        for jid, status_, n in db.execute(
            select(JobInvite.job_id, JobInvite.status, func.count(JobInvite.id))
            .where(JobInvite.job_id.in_(ids))
            .group_by(JobInvite.job_id, JobInvite.status)
        ):
            invited[jid] = invited.get(jid, 0) + n
            if status_ == "accepted":
                accepted[jid] = n
        shortlisted = dict(db.execute(
            select(JobShortlist.job_id, func.count(JobShortlist.id))
            .where(JobShortlist.job_id.in_(ids))
            .group_by(JobShortlist.job_id)
        ).all())

    items = [
        {
            **_job_out(j),
            "invitedCount": invited.get(j.id, 0),
            "acceptedCount": accepted.get(j.id, 0),
            "shortlistedCount": shortlisted.get(j.id, 0),
        }
        for j in jobs_
    ]
    return {"success": True, "data": {"items": items, **_page_meta(total, page, page_size)}}


# ---- Employer: shortlist candidates for a job
@router.post("/employer/{job_id}/shortlist", status_code=201)
def shortlist_candidates(
    job_id: int,
    payload: ShortlistCreate,
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = _my_job_or_404(db, job_id, user)
    if not job:
        return _emp_error(404, "Job not found.")

    requested = set(payload.student_ids)
    valid = set(db.scalars(select(User.id).where(User.id.in_(requested), User.role == "student")))
    already = set(db.scalars(
        select(JobShortlist.student_id).where(
            JobShortlist.job_id == job.id, JobShortlist.student_id.in_(valid)
        )
    ))
    new = valid - already
    note = payload.note.strip() if payload.note and payload.note.strip() else None
    db.add_all([
        JobShortlist(job_id=job.id, student_id=sid, shortlisted_by=user.id, note=note)
        for sid in sorted(new)
    ])
    db.commit()

    return {
        "success": True,
        "message": f"{len(new)} candidate(s) shortlisted.",
        "data": {
            "jobId": job.id,
            "shortlisted": len(new),
            "alreadyShortlisted": sorted(already),
            "invalid": sorted(requested - valid),
        },
    }


# ---- Employer: shortlisted candidates of a job
@router.get("/employer/{job_id}/shortlisted")
def shortlisted_candidates(
    job_id: int,
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50, alias="pageSize"),
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = _my_job_or_404(db, job_id, user)
    if not job:
        return _emp_error(404, "Job not found.")

    conds = [JobShortlist.job_id == job.id]
    if search and search.strip():
        term = f"%{search.strip()}%"
        conds.append(or_(User.first_name.ilike(term), User.last_name.ilike(term),
                         User.email.ilike(term), StudentProfile.course.ilike(term)))

    def _joined(stmt):
        return (
            stmt.join(User, User.id == JobShortlist.student_id)
            .outerjoin(StudentProfile, StudentProfile.user_id == User.id)
            .where(*conds)
        )

    total = db.scalar(_joined(select(func.count(JobShortlist.id)))) or 0
    rows = db.execute(
        _joined(select(JobShortlist, User, StudentProfile))
        .order_by(JobShortlist.created_at.desc(), JobShortlist.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    ids = [u.id for _, u, _ in rows]
    invites, perf, courses = {}, {}, defaultdict(list)
    if ids:
        invites = {
            i.student_id: i for i in db.scalars(
                select(JobInvite)
                .where(JobInvite.job_id == job.id, JobInvite.student_id.in_(ids))
                .options(selectinload(JobInvite.answers).selectinload(InviteAnswer.question))
            )
        }
        perf = _performance(db, ids)
        for sid, name in db.execute(
            select(Enrollment.student_id, Course.full_name)
            .join(Course, Course.id == Enrollment.course_id)
            .where(Enrollment.student_id.in_(ids))
        ):
            courses[sid].append(name)

    items = []
    for sl, u, sp in rows:
        inv = invites.get(u.id)
        score, parts = perf.get(u.id, (None, {}))
        items.append({
            "shortlistId": sl.id,
            "studentId": u.id,
            "firstName": u.first_name,
            "lastName": u.last_name,
            "email": u.email,
            "phone": u.phone,
            "city": u.city,
            "educationLevel": sp.education_level if sp else None,
            "course": sp.course if sp else None,
            "courses": courses.get(u.id, []),
            "performanceScore": score,
            "performanceBreakdown": parts,
            "inviteStatus": inv.status if inv else None,
            "answers": [
                {"questionId": a.question_id, "question": a.question.question_text, "answer": a.answer}
                for a in (inv.answers if inv else [])
            ],
            "note": sl.note,
            "shortlistedAt": sl.created_at.isoformat() if sl.created_at else None,
        })

    return {
        "success": True,
        "data": {"job": {"id": job.id, "role": job.role}, "items": items,
                 **_page_meta(total, page, page_size)},
    }


# ---- Employer: remove a candidate from the shortlist
@router.delete("/employer/{job_id}/shortlist/{student_id}")
def remove_from_shortlist(
    job_id: int,
    student_id: int,
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = _my_job_or_404(db, job_id, user)
    if not job:
        return _emp_error(404, "Job not found.")
    row = db.scalar(select(JobShortlist).where(
        JobShortlist.job_id == job.id, JobShortlist.student_id == student_id))
    if not row:
        return _emp_error(404, "This candidate is not shortlisted for the job.")
    db.delete(row)
    db.commit()
    return {"success": True, "message": "Candidate removed from the shortlist."}


# =====================================================================================
# JOB STATUS (employer)  +  MY APPLIED JOBS (student)
#
#   PATCH /api/jobs/employer/{job_id}/status    employer switches one of his jobs active / inactive
#   GET   /api/jobs/applied                     student: jobs I applied to + shortlisted or not
#
# "Applied" = the student accepted the employer's invite (and answered its questions), the same
# rule GET /api/jobs/{job_id}/applicants uses. "shortlisted" = the employer shortlisted that
# student for the job (POST /api/jobs/employer/{job_id}/shortlist); everyone else is
# "not_shortlisted".
# =====================================================================================
class JobStatusUpdate(CamelModel):
    is_active: bool  # JSON: {"isActive": false}


# ---- Employer: make a job active / inactive
@router.patch("/employer/{job_id}/status")
def set_job_status(
    job_id: int,
    payload: JobStatusUpdate,
    user: User = Depends(require_role("employer")),
    db: Session = Depends(get_db),
):
    job = _my_job_or_404(db, job_id, user)
    if not job:
        return _emp_error(404, "Job not found.")
    row = db.get(JobActiveStatus, job.id)
    if row is None:
        row = JobActiveStatus(job_id=job.id, is_active=payload.is_active, updated_by=user.id)
        db.add(row)
    else:
        row.is_active = payload.is_active
        row.updated_by = user.id
    db.commit()
    return {
        "success": True,
        "message": "Job activated." if payload.is_active else "Job deactivated.",
        "data": {"jobId": job.id, "role": job.role, "isActive": payload.is_active},
    }


# ---- Student: jobs I applied to, with the shortlist result
@router.get("/applied")
def my_applied_jobs(
    shortlist_status: Literal["shortlisted", "not_shortlisted"] | None = Query(None, alias="shortlistStatus"),
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50, alias="pageSize"),
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    shortlisted_sq = select(JobShortlist.job_id).where(JobShortlist.student_id == user.id)
    conds = [JobInvite.student_id == user.id, JobInvite.status == "accepted"]
    if shortlist_status == "shortlisted":
        conds.append(JobInvite.job_id.in_(shortlisted_sq))
    elif shortlist_status == "not_shortlisted":
        conds.append(JobInvite.job_id.not_in(shortlisted_sq))
    if search and search.strip():
        term = f"%{search.strip()}%"
        conds.append(or_(EmployerJob.role.ilike(term), EmployerJob.location.ilike(term),
                         EmployerJob.skills.ilike(term), User.institution.ilike(term)))

    def _joined(stmt):
        return (
            stmt.join(EmployerJob, EmployerJob.id == JobInvite.job_id)
            .join(User, User.id == EmployerJob.employer_id)  # the employer = company name
            .where(*conds)
        )

    total = db.scalar(_joined(select(func.count(JobInvite.id)))) or 0
    rows = db.execute(
        _joined(select(JobInvite, EmployerJob, User.institution))
        .order_by(JobInvite.responded_at.desc(), JobInvite.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    ids = [job.id for _, job, _ in rows]
    shortlisted_at, inactive_ids = {}, set()
    if ids:
        shortlisted_at = dict(db.execute(
            select(JobShortlist.job_id, JobShortlist.created_at)
            .where(JobShortlist.student_id == user.id, JobShortlist.job_id.in_(ids))
        ).all())
        inactive_ids = set(db.scalars(select(JobActiveStatus.job_id).where(
            JobActiveStatus.job_id.in_(ids), JobActiveStatus.is_active.is_(False))))

    items = []
    for inv, job, company in rows:
        is_short = job.id in shortlisted_at
        when = shortlisted_at.get(job.id)
        items.append({
            "applicationId": inv.id,
            "appliedAt": inv.responded_at.isoformat() if inv.responded_at else None,
            "shortlistStatus": "shortlisted" if is_short else "not_shortlisted",
            "isShortlisted": is_short,
            "shortlistedAt": when.isoformat() if when else None,
            "job": {
                "id": job.id,
                "role": job.role,
                "company": company,
                "jobType": job.job_type,
                "location": job.location,
                "workMode": job.work_mode,
                "experience": job.experience,
                "skills": [x.strip() for x in (job.skills or "").split(",") if x.strip()],
                "isActive": job.id not in inactive_ids,
            },
        })
    return {"success": True, "data": {"items": items, **_page_meta(total, page, page_size)}}