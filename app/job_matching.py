"""Explainable course-to-job ranking; no extra OpenAI requests."""
import re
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

def has(text, term):
    return bool(re.search(r'(?<![\w])'+re.escape(term.casefold())+r'(?![\w])', text.casefold()))

def enrolled_courses(db, user_id):
    return list(db.scalars(select(Course.full_name).join(Enrollment, Enrollment.course_id==Course.id).where(Enrollment.student_id==user_id).order_by(Course.id)).all())

def match_job(row, courses):
    title = str(row.get('title') or '')
    body = ' '.join(str(row.get(k) or '') for k in ('description','tags'))
    score=0; matched=[]; skills=set()
    for course in courses:
        terms=set()
        for key, aliases in SKILLS.items():
            if has(course,key): terms.update(aliases)
        terms.update(t for t in re.findall(r'[a-z0-9+#.]+',course.casefold()) if len(t)>=3 and t not in STOP)
        hits={t for t in terms if has(title,t) or has(body,t)}
        if hits:
            matched.append(course); skills.update(hits)
            score += sum(5 if has(title,t) else 2 for t in hits)
    return score, matched, sorted(skills)
