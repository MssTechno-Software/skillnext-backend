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
from app.job_salary import verify_salary, market_salary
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
            rows = get_feed(db, name, scope)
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
    now = datetime.now(timezone.utc)
    courses = enrolled_courses(db, user.id) if scope == "canada" else []
    rates = {}  # CAD-only advertised salary policy; no FX sync required
    out, seen = [], set()
    for row in jobs:
        if scope == "canada" and not matches_canada(row):
            continue
        if location and location.lower() not in (row.get("location") or "").lower() and not (scope == "canada" and location.lower() == "canada"):
            continue
        text = " ".join(str(row.get(k) or "") for k in ("title", "description", "company", "tags")).lower()
        if terms and not all(t in text for t in terms):
            continue
        if category and not any(re.search(r"\b" + re.escape(t) + r"\b", text) for t in category_terms[category]):
            continue
        if work_mode and row.get("work_mode") != work_mode:
            continue
        if employment_type and re.sub(r"[^a-z]", "", employment_type.lower()) not in re.sub(r"[^a-z]", "", (row.get("employment_type") or "").lower()):
            continue
        if full_time and re.sub(r"[^a-z]", "", (row.get("employment_type") or "").lower()) != "fulltime":
            continue
        if max_days_old:
            posted = parsed_date(row.get("posted_at"))
            if not posted or posted < now - timedelta(days=max_days_old):
                continue
        if scope == "canada":
            row = verify_salary(row)
            row = cad_salary(row, rates)
            row["salary_status"] = "advertised" if row.get("salary_currency") == "CAD" else "unavailable"
        if salary_min is not None:
            # The existing Canada filter is CAD/year; never compare other currencies/periods.
            if scope != "canada" or row.get("salary_currency") != "CAD" or row.get("salary_period") != "year" or row.get("salary_min") is None or row["salary_min"] < salary_min:
                continue
        score, matched, skills = match_job(row, courses)
        job_model = CanadaJobOut if scope == "canada" else JobOut
        j = job_model(**row, is_recommended=score>0, match_score=score, matched_courses=matched, matched_skills=skills)
        key = (j.title.casefold(), j.company.casefold(), (j.location or "").casefold()) if j.company else (j.apply_url,)
        if key in seen:
            continue
        seen.add(key)
        out.append(j)
    if sort == "date":
        out.sort(key=lambda j: j.posted_at or "", reverse=True)
    else:
        out.sort(key=lambda j: sum(t in j.title.lower() for t in terms), reverse=True)
    if scope == "canada":
        # Stable sort preserves requested order within equal recommendation scores.
        out.sort(key=lambda j: j.match_score, reverse=True)
    recommended_total = sum(j.is_recommended for j in out)
    start = (page - 1) * per_page
    selected = out[start:start+per_page]
    if scope == "canada":
        for job in selected:
            if job.salary_status == "unavailable":
                job.market_salary = market_salary(db, {"title": job.title})
    response_model = CanadaJobsOut if scope == "canada" else JobsOut
    return ApiResponse(data=response_model(page=page, per_page=per_page, total=len(out), jobs=selected,
        recommended_total=recommended_total, based_on_courses=courses,
        search_links=_search_links(q, location or ("Canada" if scope == "canada" else "Worldwide")), providers=providers,
        provider_links={"jobicy": "https://jobicy.com", "yubhub": "https://yubhub.co", "jobbank": "https://www.jobbank.gc.ca"},
        coverage_note="Canada-only recent public feed snapshots (including international endpoint); not comprehensive vacancies. Remote eligibility is not a visa or work authorization guarantee. Only original or verified CAD advertised salaries are displayed; other currencies and unavailable salaries are null. Market salary is a separate national occupational benchmark, not an employer offer. Salary filter uses annual CAD minimum only. Course matches are learning relevance, not proof of job eligibility."))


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
