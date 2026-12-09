# """Explainable course-to-job ranking; no extra OpenAI requests."""
# import re
# from sqlalchemy import select
# from app.models import Course, Enrollment

# # Conservative synonyms and adjacent technologies; not a claim of qualification.
# SKILLS = {
#     'python': ('python','django','flask','fastapi'),
#     'java': ('java','spring boot','spring framework','j2ee'),
#     'javascript': ('javascript','typescript','node.js','react','angular'),
#     'react': ('react','reactjs','react.js','next.js'),
#     'angular': ('angular','typescript'),
#     'sql': ('sql','postgresql','mysql','database developer'),
#     'data science': ('data scientist','data science','machine learning','pandas'),
#     'machine learning': ('machine learning','ml engineer','tensorflow','pytorch'),
#     'software testing': ('software testing','qa engineer','sdet','selenium','test automation'),
#     'selenium': ('selenium','test automation','sdet'),
#     'devops': ('devops','kubernetes','docker','ci/cd'),
#     'cyber security': ('cyber security','cybersecurity','security analyst','soc analyst'),
#     'accounting': ('accounting','accountant','bookkeeping'),
#     'digital marketing': ('digital marketing','seo','paid social'),
# }
# STOP = set('a an the and or for of to in with course programming introduction intro basics fundamentals beginner advanced development training certification professional level complete learning master'.split())

# def has(text, term):
#     return bool(re.search(r'(?<![\w])'+re.escape(term.casefold())+r'(?![\w])', text.casefold()))

# def enrolled_courses(db, user_id):
#     return list(db.scalars(select(Course.full_name).join(Enrollment, Enrollment.course_id==Course.id).where(Enrollment.student_id==user_id).order_by(Course.id)).all())

# def match_job(row, courses):
#     title = str(row.get('title') or '')
#     body = ' '.join(str(row.get(k) or '') for k in ('description','tags'))
#     score=0; matched=[]; skills=set()
#     for course in courses:
#         terms=set()
#         for key, aliases in SKILLS.items():
#             if has(course,key): terms.update(aliases)
#         terms.update(t for t in re.findall(r'[a-z0-9+#.]+',course.casefold()) if len(t)>=3 and t not in STOP)
#         hits={t for t in terms if has(title,t) or has(body,t)}
#         if hits:
#             matched.append(course); skills.update(hits)
#             score += sum(5 if has(title,t) else 2 for t in hits)
#     return score, matched, sorted(skills)


"""Explainable course-to-job ranking; no extra OpenAI requests."""
import re
from functools import lru_cache
from sqlalchemy import select
from app.models import Course, Enrollment

# Conservative synonyms and adjacent technologies; not a claim of qualification.
SKILLS = {
    'python': ('python','django','flask','fastapi'),
    'java': ('java','spring boot','spring framework','j2ee'),
    'javascript': ('javascript','typescript','node.js','react','angular'),
    'react': ('react','reactjs','react.js','next.js'),
    'angular': ('angular','typescript'),
    'sql': ('sql','postgresql','mysql','database developer'),
    'data science': ('data scientist','data science','machine learning','pandas'),
    'machine learning': ('machine learning','ml engineer','tensorflow','pytorch'),
    'software testing': ('software testing','qa engineer','sdet','selenium','test automation'),
    'selenium': ('selenium','test automation','sdet'),
    'devops': ('devops','kubernetes','docker','ci/cd'),
    'cyber security': ('cyber security','cybersecurity','security analyst','soc analyst'),
    'accounting': ('accounting','accountant','bookkeeping'),
    'digital marketing': ('digital marketing','seo','paid social'),
}
STOP = set('a an the and or for of to in with course programming introduction intro basics fundamentals beginner advanced development training certification professional level complete learning master'.split())


@lru_cache(maxsize=4096)
def _rx(term):
    return re.compile(r'(?<![\w])'+re.escape(term)+r'(?![\w])')


def has(text, term):
    text = text.casefold(); term = term.casefold()
    return term in text and bool(_rx(term).search(text))


def enrolled_courses(db, user_id):
    return list(db.scalars(select(Course.full_name).join(Enrollment, Enrollment.course_id==Course.id).where(Enrollment.student_id==user_id).order_by(Course.id)).all())


@lru_cache(maxsize=256)
def _course_terms(courses):
    """Search terms of each enrolled course. Built once per set of courses, not once per job."""
    out = []
    for course in courses:
        terms=set()
        for key, aliases in SKILLS.items():
            if has(course,key): terms.update(aliases)
        terms.update(t for t in re.findall(r'[a-z0-9+#.]+',course.casefold()) if len(t)>=3 and t not in STOP)
        out.append((course, tuple(sorted(t.casefold() for t in terms))))
    return tuple(out)


def match_job(row, courses):
    if not courses:
        return 0, [], []
    title = str(row.get('title') or '').casefold()
    body = ' '.join(str(row.get(k) or '') for k in ('description','tags')).casefold()
    score=0; matched=[]; skills=set()
    for course, terms in _course_terms(tuple(courses)):
        hits=set(); in_title=set()
        for t in terms:
            if t in title and _rx(t).search(title):
                hits.add(t); in_title.add(t)
            elif t in body and _rx(t).search(body):
                hits.add(t)
        if hits:
            matched.append(course); skills.update(hits)
            score += sum(5 if t in in_title else 2 for t in hits)
    return score, matched, sorted(skills)