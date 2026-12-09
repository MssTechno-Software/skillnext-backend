# # """Career roadmaps for the student chatbot - built live, nothing is typed in by hand.

# # Where the data comes from (see app/career_providers.py)
# #   * Roles + the skills to learn, in order: generated from the student's enrolled courses
# #     (and the question) - at least 5 different roles.
# #   * Salaries by experience: real US job-ad data from Adzuna, per role and level. Never invented;
# #     when Adzuna is not configured / reachable the list is empty and `dataSources` says why.
# #   * Progress: computed here from the database. Each step is
# #         "completed"   the student finished an enrolled course that teaches it
# #         "in_progress" the student is enrolled in a course that teaches it
# #         "next"        the first step still to learn
# #         "upcoming"    later steps
# #     and, when our catalog has a course that teaches a step, its id/name is attached.
# # """

# # import copy
# # import re
# # from typing import Literal

# # from sqlalchemy.orm import Session

# # from app.career_providers import get_paths, get_salaries
# # from app.schemas import CamelModel

# # SALARY_NOTE = (
# #     "Approximate yearly salary in US dollars (USD), taken from current US job advertisements "
# #     "(Adzuna): the middle range (25th-75th percentile) of advertised pay for that experience level. "
# #     "Real pay varies by city, company, skills and negotiation."
# # )


# # # ================================================================== schemas
# # class SalaryBandOut(CamelModel):
# #     level: Literal["fresher", "intermediate", "advanced"]
# #     experience: str
# #     job_title: str
# #     min_usd: int
# #     max_usd: int
# #     average_usd: int
# #     sample_size: int | None = None  # how many job ads the range is based on
# #     source: str = "Adzuna"
# #     currency: str = "USD"
# #     period: str = "per year"


# # class RoadmapStepOut(CamelModel):
# #     order: int
# #     skill: str
# #     description: str
# #     status: Literal["completed", "in_progress", "next", "upcoming"]
# #     # the student's own enrolled course that covers this step (if any)
# #     enrolled_course_id: int | None = None
# #     enrolled_course_name: str | None = None
# #     # a course from our catalog the student can enrol in to learn this step (if any)
# #     catalog_course_id: int | None = None
# #     catalog_course_name: str | None = None


# # class CareerRoadmapOut(CamelModel):
# #     role: str
# #     summary: str
# #     match_reason: str
# #     based_on_courses: list[str]
# #     path: str  # e.g. "Python -> FastAPI -> SQL -> Python Backend Developer"
# #     progress_percentage: float  # share of the steps already completed / in progress
# #     steps: list[RoadmapStepOut]
# #     salaries: list[SalaryBandOut]
# #     salary_note: str = SALARY_NOTE


# # _STOP = {"the", "and", "for", "with", "course", "courses", "what", "which", "that", "this",
# #          "can", "you", "are", "how", "should", "take", "give", "show", "tell", "about",
# #          "from", "need", "want", "please", "role", "roles", "my", "me", "after", "become",
# #          "learn", "path", "roadmap", "salary", "salaries", "programming", "development"}
# # _KNOWN_RE = re.compile(r"\b(after|know|knew|completed|finished|learned|learnt|done|already)\b")


# # def _tok(text: str | None) -> set[str]:
# #     if not text:
# #         return set()
# #     out = {t.strip(".") for t in re.findall(r"[a-z0-9+#.\-]{2,}", text.lower())}
# #     out |= {t.replace("-", "") for t in out if "-" in t}
# #     return {t for t in out if t and t not in _STOP}


# # # ================================================================== builders
# # def _salaries(bands: list[dict]) -> list[SalaryBandOut]:
# #     return [
# #         SalaryBandOut(
# #             level=b["level"], experience=b["experience"], job_title=b["job_title"],
# #             min_usd=b["min"], max_usd=b["max"], average_usd=b["average"],
# #             sample_size=b.get("sample_size"),
# #         )
# #         for b in bands
# #     ]


# # def _build_one(path: dict, bands: list[dict], enrolled: list[dict], catalog: list[dict],
# #                msg_tokens: set[str], said_known: bool) -> CareerRoadmapOut:
# #     enrolled_ids = {c["course_id"] for c in enrolled}
# #     steps: list[RoadmapStepOut] = []
# #     based_on: list[str] = []
# #     for i, st in enumerate(path["steps"], start=1):
# #         skill, desc, kw = st["skill"], st["description"], set(st["keywords"])
# #         mine = [c for c in enrolled if c["tokens"] & kw]
# #         mine.sort(key=lambda c: not c["completed"])  # a completed course wins
# #         if mine:
# #             course = mine[0]
# #             status = "completed" if course["completed"] else "in_progress"
# #             steps.append(RoadmapStepOut(
# #                 order=i, skill=skill, description=desc, status=status,
# #                 enrolled_course_id=course["course_id"], enrolled_course_name=course["name"],
# #             ))
# #             if course["name"] not in based_on:
# #                 based_on.append(course["name"])
# #             continue
# #         # "after java" / "I know python": the question itself says the student already knows the
# #         # first step(s), even without an enrolled course. Only the unbroken start of the path.
# #         if said_known and (kw & msg_tokens) and all(
# #             x.status in ("completed", "in_progress") for x in steps
# #         ):
# #             steps.append(RoadmapStepOut(order=i, skill=skill, description=desc, status="completed"))
# #             continue
# #         match = next((c for c in catalog
# #                       if c["course_id"] not in enrolled_ids and c["tokens"] & kw), None)
# #         steps.append(RoadmapStepOut(
# #             order=i, skill=skill, description=desc, status="upcoming",
# #             catalog_course_id=match["course_id"] if match else None,
# #             catalog_course_name=match["name"] if match else None,
# #         ))
# #     # the first step the student has not started is "next"
# #     for s in steps:
# #         if s.status == "upcoming":
# #             s.status = "next"
# #             break

# #     reason = (
# #         "Matches your course(s): " + ", ".join(based_on) + "."
# #         if based_on else "A popular path you can start from the beginning."
# #     )
# #     done = sum(1 for s in steps if s.status in ("completed", "in_progress"))
# #     return CareerRoadmapOut(
# #         role=path["role"], summary=path["summary"], match_reason=reason,
# #         based_on_courses=based_on,
# #         path=" -> ".join([st["label"] for st in path["steps"]] + [path["role"]]),
# #         progress_percentage=round(done / len(steps) * 100, 1) if steps else 0.0,
# #         steps=steps, salaries=_salaries(bands),
# #     )


# # def build_career_roadmaps(
# #     db: Session,
# #     message: str,
# #     progress: list,   # CourseProgressOut items (the student's enrolled courses)
# #     catalog: list,    # [(course_id, full_name, short_name, category_name), ...] visible courses
# # ) -> tuple[list[CareerRoadmapOut], list[str], dict[str, str]]:
# #     """Return (at least 5 roadmaps for this student, other roles to explore, data source status)."""
# #     enrolled = [
# #         {
# #             "course_id": p.course_id,
# #             "name": p.course_name,
# #             "completed": bool(p.is_completed or p.final_assessment_passed),
# #             "tokens": _tok(f"{p.course_name} {p.category}"),
# #         }
# #         for p in progress
# #     ]
# #     cat = [
# #         {"course_id": cid, "name": full, "tokens": _tok(f"{full} {short} {category}")}
# #         for cid, full, short, category in catalog
# #     ]
# #     paths, explore, paths_status = get_paths(
# #         db, message,
# #         courses=[(p.course_name, p.category) for p in progress],
# #         categories=sorted({c[3] for c in catalog}),
# #     )
# #     bands, salary_status = get_salaries(db, paths) if paths else ([], "unavailable")

# #     if not message.strip() and enrolled:
# #         # Nothing asked: every path must start from what the student is already learning, even
# #         # when the model left that foundation out (e.g. a Python course -> first step "Python").
# #         paths = copy.deepcopy(paths)  # never edit the cached copy
# #         for path in paths:
# #             if not any(_tok(" ".join(st["keywords"])) & c["tokens"] for st in path["steps"] for c in enrolled):
# #                 c = enrolled[0]
# #                 path["steps"].insert(0, {
# #                     "skill": c["name"], "label": c["name"][:40],
# #                     "description": "The course you are enrolled in - the foundation of this path.",
# #                     "keywords": sorted(c["tokens"]),
# #                 })

# #     msg_tokens = _tok(message)
# #     said_known = bool(_KNOWN_RE.search(message.lower()))
# #     roadmaps = [
# #         _build_one(path, bands[i], enrolled, cat, msg_tokens, said_known)
# #         for i, path in enumerate(paths)
# #     ]
# #     if not message.strip():
# #         # nothing asked: roles the student's enrolled courses already lead towards come first.
# #         # (When a role was asked for by name, the model's order - that role first - is kept.)
# #         roadmaps.sort(key=lambda r: (not r.based_on_courses, -r.progress_percentage))
# #     return roadmaps, explore, {"paths": paths_status, "salaries": salary_status}

# """Career roadmaps for the student chatbot - built live, nothing is typed in by hand.

# Where the data comes from (see app/career_providers.py)
#   * Roles + the skills to learn, in order: generated from the student's enrolled courses
#     (and the question) - at least 5 different roles.
#   * Salaries by experience: Canadian occupational hourly wages. Never invented;
#     when local Canadian wage data is missing the list is empty and `dataSources` says why.
#   * Progress: computed here from the database. Each step is
#         "completed"   the student finished an enrolled course that teaches it
#         "in_progress" the student is enrolled in a course that teaches it
#         "next"        the first step still to learn
#         "upcoming"    later steps
#     and, when our catalog has a course that teaches a step, its id/name is attached.
# """

# import copy
# import re
# from typing import Literal

# from sqlalchemy.orm import Session

# from app.career_providers import get_paths, get_salaries
# from app.schemas import CamelModel

# SALARY_NOTE = "Canada Job Bank national occupational hourly wages (CAD), not experience-specific salaries."

# class SalaryBandOut(CamelModel):
#     level: Literal["occupational"]
#     experience: str
#     job_title: str
#     min_cad: float
#     max_cad: float
#     median_cad: float | None = None
#     min_usd: int | None = None
#     max_usd: int | None = None
#     average_usd: int | None = None
#     median_usd: int | None = None
#     data_year: int | None = None
#     occupation_code: str | None = None
#     occupation_title: str | None = None
#     sample_size: int | None = None
#     source: str = "Canada Job Bank / ESDC"
#     currency: str = "CAD"
#     period: str = "per hour"


# class RoadmapStepOut(CamelModel):
#     order: int
#     skill: str
#     description: str
#     status: Literal["completed", "in_progress", "next", "upcoming"]
#     # the student's own enrolled course that covers this step (if any)
#     enrolled_course_id: int | None = None
#     enrolled_course_name: str | None = None
#     # a course from our catalog the student can enrol in to learn this step (if any)
#     catalog_course_id: int | None = None
#     catalog_course_name: str | None = None


# class CareerRoadmapOut(CamelModel):
#     role: str
#     summary: str
#     match_reason: str
#     based_on_courses: list[str]
#     path: str  # e.g. "Python -> FastAPI -> SQL -> Python Backend Developer"
#     progress_percentage: float  # share of the steps already completed / in progress
#     steps: list[RoadmapStepOut]
#     salaries: list[SalaryBandOut]
#     salary_note: str = SALARY_NOTE


# _STOP = {"the", "and", "for", "with", "course", "courses", "what", "which", "that", "this",
#          "can", "you", "are", "how", "should", "take", "give", "show", "tell", "about",
#          "from", "need", "want", "please", "role", "roles", "my", "me", "after", "become",
#          "learn", "path", "roadmap", "salary", "salaries", "programming", "development"}
# _KNOWN_RE = re.compile(r"\b(after|know|knew|completed|finished|learned|learnt|done|already)\b")


# def _tok(text: str | None) -> set[str]:
#     if not text:
#         return set()
#     out = {t.strip(".") for t in re.findall(r"[a-z0-9+#.\-]{2,}", text.lower())}
#     out |= {t.replace("-", "") for t in out if "-" in t}
#     return {t for t in out if t and t not in _STOP}


# # ================================================================== builders
# def _salaries(bands: list[dict]) -> list[SalaryBandOut]:
#     return [
#         SalaryBandOut(
#             level=b["level"], experience=b["experience"], job_title=b["job_title"],
#             min_cad=b["min"], max_cad=b["max"],
#             median_cad=b.get("median"), data_year=b.get("data_year"),
#             occupation_code=b.get("occupation_code"), occupation_title=b.get("occupation_title"),
#             sample_size=b.get("sample_size"),
#         )
#         for b in bands
#     ]


# def _build_one(path: dict, bands: list[dict], enrolled: list[dict], catalog: list[dict],
#                msg_tokens: set[str], said_known: bool) -> CareerRoadmapOut:
#     enrolled_ids = {c["course_id"] for c in enrolled}
#     steps: list[RoadmapStepOut] = []
#     based_on: list[str] = []
#     for i, st in enumerate(path["steps"], start=1):
#         skill, desc, kw = st["skill"], st["description"], set(st["keywords"])
#         mine = [c for c in enrolled if c["tokens"] & kw]
#         mine.sort(key=lambda c: not c["completed"])  # a completed course wins
#         if mine:
#             course = mine[0]
#             status = "completed" if course["completed"] else "in_progress"
#             steps.append(RoadmapStepOut(
#                 order=i, skill=skill, description=desc, status=status,
#                 enrolled_course_id=course["course_id"], enrolled_course_name=course["name"],
#             ))
#             if course["name"] not in based_on:
#                 based_on.append(course["name"])
#             continue
#         # "after java" / "I know python": the question itself says the student already knows the
#         # first step(s), even without an enrolled course. Only the unbroken start of the path.
#         if said_known and (kw & msg_tokens) and all(
#             x.status in ("completed", "in_progress") for x in steps
#         ):
#             steps.append(RoadmapStepOut(order=i, skill=skill, description=desc, status="completed"))
#             continue
#         match = next((c for c in catalog
#                       if c["course_id"] not in enrolled_ids and c["tokens"] & kw), None)
#         steps.append(RoadmapStepOut(
#             order=i, skill=skill, description=desc, status="upcoming",
#             catalog_course_id=match["course_id"] if match else None,
#             catalog_course_name=match["name"] if match else None,
#         ))
#     # the first step the student has not started is "next"
#     for s in steps:
#         if s.status == "upcoming":
#             s.status = "next"
#             break

#     reason = (
#         "Matches your course(s): " + ", ".join(based_on) + "."
#         if based_on else "A popular path you can start from the beginning."
#     )
#     done = sum(1 for s in steps if s.status in ("completed", "in_progress"))
#     return CareerRoadmapOut(
#         role=path["role"], summary=path["summary"], match_reason=reason,
#         based_on_courses=based_on,
#         path=" -> ".join([st["label"] for st in path["steps"]] + [path["role"]]),
#         progress_percentage=round(done / len(steps) * 100, 1) if steps else 0.0,
#         steps=steps, salaries=_salaries(bands),
#     )


# def build_career_roadmaps(
#     db: Session,
#     message: str,
#     progress: list,   # CourseProgressOut items (the student's enrolled courses)
#     catalog: list,    # [(course_id, full_name, short_name, category_name), ...] visible courses
# ) -> tuple[list[CareerRoadmapOut], list[str], dict[str, str]]:
#     """Return (at least 5 roadmaps for this student, other roles to explore, data source status)."""
#     enrolled = [
#         {
#             "course_id": p.course_id,
#             "name": p.course_name,
#             "completed": bool(p.is_completed or p.final_assessment_passed),
#             "tokens": _tok(f"{p.course_name} {p.category}"),
#         }
#         for p in progress
#     ]
#     cat = [
#         {"course_id": cid, "name": full, "tokens": _tok(f"{full} {short} {category}")}
#         for cid, full, short, category in catalog
#     ]
#     paths, explore, paths_status = get_paths(
#         db, message,
#         courses=[(p.course_name, p.category) for p in progress],
#         categories=sorted({c[3] for c in catalog}),
#     )
#     bands, salary_status = get_salaries(db, paths) if paths else ([], "unavailable")

#     if not message.strip() and enrolled:
#         # Nothing asked: every path must start from what the student is already learning, even
#         # when the model left that foundation out (e.g. a Python course -> first step "Python").
#         paths = copy.deepcopy(paths)  # never edit the cached copy
#         for path in paths:
#             if not any(_tok(" ".join(st["keywords"])) & c["tokens"] for st in path["steps"] for c in enrolled):
#                 c = enrolled[0]
#                 path["steps"].insert(0, {
#                     "skill": c["name"], "label": c["name"][:40],
#                     "description": "The course you are enrolled in - the foundation of this path.",
#                     "keywords": sorted(c["tokens"]),
#                 })

#     msg_tokens = _tok(message)
#     said_known = bool(_KNOWN_RE.search(message.lower()))
#     roadmaps = [
#         _build_one(path, bands[i], enrolled, cat, msg_tokens, said_known)
#         for i, path in enumerate(paths)
#     ]
#     if not message.strip():
#         # nothing asked: roles the student's enrolled courses already lead towards come first.
#         # (When a role was asked for by name, the model's order - that role first - is kept.)
#         roadmaps.sort(key=lambda r: (not r.based_on_courses, -r.progress_percentage))
#     return roadmaps, explore, {"paths": paths_status, "salaries": salary_status}


"""Career roadmaps for the student chatbot - built live, nothing is typed in by hand.

Where the data comes from (see app/career_providers.py)
  * Roles + the skills to learn, in order: generated from the student's enrolled courses
    (and the question) - at least 5 different roles.
  * Salaries: Canadian occupational wages shown as YEARLY minimum - maximum (CAD). Never invented;
    when local Canadian wage data is missing the list is empty and `dataSources` says why.
  * Progress: computed here from the database. Each step is
        "completed"   the student finished an enrolled course that teaches it
        "in_progress" the student is enrolled in a course that teaches it
        "next"        the first step still to learn
        "upcoming"    later steps
    and, when our catalog has a course that teaches a step, its id/name is attached.
"""

import copy
import re
from typing import Literal

from sqlalchemy.orm import Session

from app.career_providers import get_paths, get_salaries
from app.schemas import CamelModel

SALARY_NOTE = "Canada Job Bank national occupational yearly salary range (CAD), minimum to maximum, not experience-specific salaries."


class SalaryBandOut(CamelModel):
    level: Literal["occupational"]
    experience: str
    job_title: str
    min_cad: float  # YEARLY minimum (CAD)
    max_cad: float  # YEARLY maximum (CAD)
    median_cad: float | None = None  # kept for the response shape; not filled (min - max only)
    min_usd: int | None = None
    max_usd: int | None = None
    average_usd: int | None = None
    median_usd: int | None = None
    data_year: int | None = None
    occupation_code: str | None = None
    occupation_title: str | None = None
    sample_size: int | None = None
    source: str = "Canada Job Bank / ESDC"
    currency: str = "CAD"
    period: str = "per year"


class RoadmapStepOut(CamelModel):
    order: int
    skill: str
    description: str
    status: Literal["completed", "in_progress", "next", "upcoming"]
    # the student's own enrolled course that covers this step (if any)
    enrolled_course_id: int | None = None
    enrolled_course_name: str | None = None
    # a course from our catalog the student can enrol in to learn this step (if any)
    catalog_course_id: int | None = None
    catalog_course_name: str | None = None


class CareerRoadmapOut(CamelModel):
    role: str
    summary: str
    match_reason: str
    based_on_courses: list[str]
    path: str  # e.g. "Python -> FastAPI -> SQL -> Python Backend Developer"
    progress_percentage: float  # share of the steps already completed / in progress
    steps: list[RoadmapStepOut]
    salaries: list[SalaryBandOut]
    salary_note: str = SALARY_NOTE


_STOP = {"the", "and", "for", "with", "course", "courses", "what", "which", "that", "this",
         "can", "you", "are", "how", "should", "take", "give", "show", "tell", "about",
         "from", "need", "want", "please", "role", "roles", "my", "me", "after", "become",
         "learn", "path", "roadmap", "salary", "salaries", "programming", "development"}
_KNOWN_RE = re.compile(r"\b(after|know|knew|completed|finished|learned|learnt|done|already)\b")


def _tok(text: str | None) -> set[str]:
    if not text:
        return set()
    out = {t.strip(".") for t in re.findall(r"[a-z0-9+#.\-]{2,}", text.lower())}
    out |= {t.replace("-", "") for t in out if "-" in t}
    return {t for t in out if t and t not in _STOP}


# ================================================================== builders
def _salaries(bands: list[dict]) -> list[SalaryBandOut]:
    return [
        SalaryBandOut(
            level=b["level"], experience=b["experience"], job_title=b["job_title"],
            min_cad=b["min"], max_cad=b["max"],
            median_cad=None, data_year=b.get("data_year"),
            occupation_code=b.get("occupation_code"), occupation_title=b.get("occupation_title"),
            sample_size=b.get("sample_size"),
        )
        for b in bands
    ]


def _build_one(path: dict, bands: list[dict], enrolled: list[dict], catalog: list[dict],
               msg_tokens: set[str], said_known: bool) -> CareerRoadmapOut:
    enrolled_ids = {c["course_id"] for c in enrolled}
    steps: list[RoadmapStepOut] = []
    based_on: list[str] = []
    for i, st in enumerate(path["steps"], start=1):
        skill, desc, kw = st["skill"], st["description"], set(st["keywords"])
        mine = [c for c in enrolled if c["tokens"] & kw]
        mine.sort(key=lambda c: not c["completed"])  # a completed course wins
        if mine:
            course = mine[0]
            status = "completed" if course["completed"] else "in_progress"
            steps.append(RoadmapStepOut(
                order=i, skill=skill, description=desc, status=status,
                enrolled_course_id=course["course_id"], enrolled_course_name=course["name"],
            ))
            if course["name"] not in based_on:
                based_on.append(course["name"])
            continue
        # "after java" / "I know python": the question itself says the student already knows the
        # first step(s), even without an enrolled course. Only the unbroken start of the path.
        if said_known and (kw & msg_tokens) and all(
            x.status in ("completed", "in_progress") for x in steps
        ):
            steps.append(RoadmapStepOut(order=i, skill=skill, description=desc, status="completed"))
            continue
        match = next((c for c in catalog
                      if c["course_id"] not in enrolled_ids and c["tokens"] & kw), None)
        steps.append(RoadmapStepOut(
            order=i, skill=skill, description=desc, status="upcoming",
            catalog_course_id=match["course_id"] if match else None,
            catalog_course_name=match["name"] if match else None,
        ))
    # the first step the student has not started is "next"
    for s in steps:
        if s.status == "upcoming":
            s.status = "next"
            break

    reason = (
        "Matches your course(s): " + ", ".join(based_on) + "."
        if based_on else "A popular path you can start from the beginning."
    )
    done = sum(1 for s in steps if s.status in ("completed", "in_progress"))
    return CareerRoadmapOut(
        role=path["role"], summary=path["summary"], match_reason=reason,
        based_on_courses=based_on,
        path=" -> ".join([st["label"] for st in path["steps"]] + [path["role"]]),
        progress_percentage=round(done / len(steps) * 100, 1) if steps else 0.0,
        steps=steps, salaries=_salaries(bands),
    )


def build_career_roadmaps(
    db: Session,
    message: str,
    progress: list,   # CourseProgressOut items (the student's enrolled courses)
    catalog: list,    # [(course_id, full_name, short_name, category_name), ...] visible courses
) -> tuple[list[CareerRoadmapOut], list[str], dict[str, str]]:
    """Return (at least 5 roadmaps for this student, other roles to explore, data source status)."""
    enrolled = [
        {
            "course_id": p.course_id,
            "name": p.course_name,
            "completed": bool(p.is_completed or p.final_assessment_passed),
            "tokens": _tok(f"{p.course_name} {p.category}"),
        }
        for p in progress
    ]
    cat = [
        {"course_id": cid, "name": full, "tokens": _tok(f"{full} {short} {category}")}
        for cid, full, short, category in catalog
    ]
    paths, explore, paths_status = get_paths(
        db, message,
        courses=[(p.course_name, p.category) for p in progress],
        categories=sorted({c[3] for c in catalog}),
    )
    bands, salary_status = get_salaries(db, paths) if paths else ([], "unavailable")

    if not message.strip() and enrolled:
        # Nothing asked: every path must start from what the student is already learning, even
        # when the model left that foundation out (e.g. a Python course -> first step "Python").
        paths = copy.deepcopy(paths)  # never edit the cached copy
        for path in paths:
            if not any(_tok(" ".join(st["keywords"])) & c["tokens"] for st in path["steps"] for c in enrolled):
                c = enrolled[0]
                path["steps"].insert(0, {
                    "skill": c["name"], "label": c["name"][:40],
                    "description": "The course you are enrolled in - the foundation of this path.",
                    "keywords": sorted(c["tokens"]),
                })

    msg_tokens = _tok(message)
    said_known = bool(_KNOWN_RE.search(message.lower()))
    roadmaps = [
        _build_one(path, bands[i], enrolled, cat, msg_tokens, said_known)
        for i, path in enumerate(paths)
    ]
    if not message.strip():
        # nothing asked: roles the student's enrolled courses already lead towards come first.
        # (When a role was asked for by name, the model's order - that role first - is kept.)
        roadmaps.sort(key=lambda r: (not r.based_on_courses, -r.progress_percentage))
    return roadmaps, explore, {"paths": paths_status, "salaries": salary_status}