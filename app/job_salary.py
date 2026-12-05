"""Conservative advertised salary verification and separate market benchmarks."""
import re
from app.canada_wages import get_salaries

# Verified correction for this exact listing, not a general Canada -> CAD rule.
TRULIOO_URL = 'https://jobs.ashbyhq.com/trulioo/af844395-738c-4a6e-825f-0d45d8873b81'

def verify_salary(row):
    r = dict(row)
    if (r.get('apply_url') == TRULIOO_URL and r.get('salary_min') == 102090
            and r.get('salary_max') == 123000 and r.get('salary_period') == 'year'):
        r['salary_currency'] = 'CAD'
        r['salary_currency_evidence'] = 'https://yubhub.co/job/senior-accountant-contract-4f2edb6b-059/'
    return r

def market_salary(db, row):
    title = str(row.get('title') or '')
    # Do not infer an occupation from an unrelated mention of Python in a description.
    patterns = [(r'\b(?:python|django|flask|fastapi) (?:backend )?developer\b|\b(?:backend|back.end|software) developer\b', 'Python Backend Developer'),
                (r'\bsoftware engineer\b', 'Software Engineer'),
                (r'\bdata scientist\b', 'Data Scientist'),
                (r'\bmachine learning engineer\b', 'Machine Learning Engineer'),
                (r'\bdevops engineer\b', 'DevOps Engineer'),
                (r'\b(?:web|frontend|front.end) developer\b', 'Web Developer'),
                (r'\b(?:sdet|software test engineer|qa automation engineer)\b', 'Software Testing')]
    role = next((role for pattern, role in patterns if re.search(pattern, title, re.I)), None)
    if not role: return None
    results, _ = get_salaries(db, [{'role': role}])
    if not results or not results[0]: return None
    s = results[0][0]
    return dict(minCad=s['min'], medianCad=s['median'], maxCad=s['max'], currency='CAD', period='hour', source='Canada Job Bank / ESDC', dataYear=s.get('data_year'), occupationCode=s.get('occupation_code'), occupationTitle=s.get('occupation_title'), geography='Canada', kind='occupational_benchmark')
