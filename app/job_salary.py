# """Advertised salary verification + related market-salary fallback.

# If a job has no advertised CAD salary, we show the Canada Job Bank / ESDC national
# wage for the closest occupation (NOC), clearly labelled as an estimate.
# """
# import re
# from app.canada_wages import get_wage_by_noc

# # Verified correction for this exact listing, not a general Canada -> CAD rule.
# TRULIOO_URL = 'https://jobs.ashbyhq.com/trulioo/af844395-738c-4a6e-825f-0d45d8873b81'

# HOURS_PER_YEAR = 2080  # 40 h x 52 weeks, used only to convert hourly benchmarks to yearly

# # (title regex, NOC code, match quality). First match wins -> keep specific rules on top.
# # "exact" = same occupation, "related" = nearest occupation (shown as such to the user).
# TITLE_TO_NOC = [
#     # Management
#     (r'engineering manager|head of engineering|vp,? engineering|director,? engineering|cto\b', '20012', 'related'),
#     (r'(?:director|head|manager).{0,25}(?:marketing technology|martech)|(?:marketing|growth) (?:manager|director)|head of marketing', '10022', 'related'),
#     (r'head of (?:talent|people|hr)|(?:hr|people|talent) (?:manager|director)', '10011', 'related'),
#     (r'(?:finance|financial) (?:manager|director)|controller|head of finance', '10010', 'related'),
#     (r'sales (?:manager|director)|head of sales|account executive|business development', '60010', 'related'),
#     # Data / AI
#     (r'data scientist|machine learning|ml engineer|ai engineer|research (?:engineer|scientist)|applied scientist', '21211', 'exact'),
#     (r'data analyst|business intelligence|bi analyst|analytics engineer', '21211', 'related'),
#     (r'data engineer|database', '21223', 'related'),
#     # Quality / testing
#     (r'\bqa\b|quality (?:engineer|assurance)|sdet|software test|test(?:er| automation)', '22222', 'exact'),
#     # Security
#     (r'security|cyber', '21220', 'exact'),
#     # Software
#     (r'software engineer|devops|sre\b|site reliability|platform engineer|cloud engineer|tech lead|technical lead|staff engineer|principal engineer', '21231', 'exact'),
#     (r'(?:rust|go|golang|python|java|node|ruby|php|scala|kotlin|swift|c\+\+|mobile|android|ios|backend|back.end|full.?stack|infrastructure|blockchain|solutions?|support|integration|systems?) (?:\w+ ){0,2}(?:engineer|developer)', '21231', 'related'),
#     (r'(?:front.end|frontend|web) (?:engineer|developer)', '21234', 'exact'),
#     (r'software developer|programmer|developer', '21232', 'exact'),
#     (r'\bengineer\b', '21231', 'related'),
#     # Product / design / people / content
#     (r'product manager|product owner|program manager|project manager|business analyst|scrum', '21221', 'related'),
#     (r'ux|ui designer|product designer|web designer', '21233', 'related'),
#     (r'designer|illustrator|creative', '52120', 'related'),
#     (r'recruiter|talent (?:partner|acquisition)|sourcer', '12101', 'related'),
#     (r'accountant|accounting|bookkeeper|auditor', '11100', 'related'),
#     (r'content (?:writer|marketer)|copywriter|technical writer|writer', '51111', 'related'),
#     (r'marketing', '11202', 'related'),
# ]

# def find_noc(title):
#     title = str(title or '').lower()
#     for pattern, code, quality in TITLE_TO_NOC:
#         if re.search(pattern, title):
#             return code, quality
#     return None, None

# def verify_salary(row):
#     r = dict(row)
#     if (r.get('apply_url') == TRULIOO_URL and r.get('salary_min') == 102090
#             and r.get('salary_max') == 123000 and r.get('salary_period') == 'year'):
#         r['salary_currency'] = 'CAD'
#         r['salary_currency_evidence'] = 'https://yubhub.co/job/senior-accountant-contract-4f2edb6b-059/'
#     return r

# def market_salary(db, row):
#     code, quality = find_noc(row.get('title'))
#     if not code:
#         return None
#     s = get_wage_by_noc(code)
#     if not s:
#         return None
#     return dict(minCad=s['min'], medianCad=s['median'], maxCad=s['max'], currency='CAD', period='hour',
#                 annualMinCad=round(s['min'] * HOURS_PER_YEAR), annualMedianCad=round(s['median'] * HOURS_PER_YEAR),
#                 annualMaxCad=round(s['max'] * HOURS_PER_YEAR),
#                 source='Canada Job Bank / ESDC', dataYear=s.get('data_year'),
#                 occupationCode=s.get('occupation_code'), occupationTitle=s.get('occupation_title'),
#                 matchQuality=quality, geography='Canada', kind='occupational_benchmark')

# def _money(v):
#     return f"${v:,.0f}"

# def salary_display(job, market):
#     """One field the frontend can always render - never null.

#     kind: 'advertised' (employer posted CAD salary)
#           'market_estimate' (Job Bank benchmark for the closest occupation)
#           'not_disclosed' (nothing reliable to show)
#     """
#     mn, mx = getattr(job, 'salary_min', None), getattr(job, 'salary_max', None)
#     cur, per = getattr(job, 'salary_currency', None), getattr(job, 'salary_period', None)
#     if cur == 'CAD' and (mn or mx):
#         lo, hi = mn or mx, mx or mn
#         text = f"{_money(lo)} - {_money(hi)} CAD / {per}" if lo != hi else f"{_money(lo)} CAD / {per}"
#         return dict(kind='advertised', min=lo, max=hi, currency='CAD', period=per, text=text,
#                     note='Advertised by employer')
#     if market:
#         lo, hi, med = market['annualMinCad'], market['annualMaxCad'], market['annualMedianCad']
#         rel = 'closest occupation' if market.get('matchQuality') == 'related' else 'same occupation'
#         return dict(kind='market_estimate', min=lo, max=hi, median=med, currency='CAD', period='year',
#                     text=f"~{_money(lo)} - {_money(hi)} CAD / year (typical {_money(med)})",
#                     note=f"Estimate, not an employer offer: Job Bank {rel} '{market['occupationTitle']}' "
#                          f"(NOC {market['occupationCode']}, {market.get('dataYear')}), hourly wage x {HOURS_PER_YEAR} h")
#     return dict(kind='not_disclosed', min=None, max=None, currency='CAD', period=None,
#                 text='Salary not disclosed', note='No advertised salary and no matching occupation benchmark')


"""Advertised salary verification + related market-salary fallback.

If a job has no advertised CAD salary, we show the Canada Job Bank / ESDC national
wage for the closest occupation (NOC), clearly labelled as an estimate.

ALL salaries leave this module as YEARLY CAD amounts, minimum to maximum only
(hourly / weekly / monthly adverts are converted to a yearly amount).
"""
import re
from app.canada_wages import get_wage_by_noc

# Verified correction for this exact listing, not a general Canada -> CAD rule.
TRULIOO_URL = 'https://jobs.ashbyhq.com/trulioo/af844395-738c-4a6e-825f-0d45d8873b81'

HOURS_PER_YEAR = 2080  # 40 h x 52 weeks, used only to convert hourly benchmarks to yearly
# how many times a pay period fits in one year
PERIODS_PER_YEAR = {'year': 1, 'month': 12, 'week': 52, 'day': 260, 'hour': HOURS_PER_YEAR}


def annualize(row):
    """Return a copy of the job row whose advertised salary is YEARLY.

    Hourly / daily / weekly / monthly adverts are multiplied up; the period becomes 'year'.
    Rows without an amount or with an unknown period are returned unchanged.
    """
    r = dict(row)
    factor = PERIODS_PER_YEAR.get(str(r.get('salary_period') or '').lower())
    if not factor or factor == 1 or not r.get('salary_currency'):
        return r
    for field in ('salary_min', 'salary_max'):
        if r.get(field) is not None:
            r[field] = round(float(r[field]) * factor)
    r['salary_period'] = 'year'
    return r


# (title regex, NOC code, match quality). First match wins -> keep specific rules on top.
# "exact" = same occupation, "related" = nearest occupation (shown as such to the user).
TITLE_TO_NOC = [
    # Management
    (r'engineering manager|head of engineering|vp,? engineering|director,? engineering|cto\b', '20012', 'related'),
    (r'(?:director|head|manager).{0,25}(?:marketing technology|martech)|(?:marketing|growth) (?:manager|director)|head of marketing', '10022', 'related'),
    (r'head of (?:talent|people|hr)|(?:hr|people|talent) (?:manager|director)', '10011', 'related'),
    (r'(?:finance|financial) (?:manager|director)|controller|head of finance', '10010', 'related'),
    (r'sales (?:manager|director)|head of sales|account executive|business development', '60010', 'related'),
    # Data / AI
    (r'data scientist|machine learning|ml engineer|ai engineer|research (?:engineer|scientist)|applied scientist', '21211', 'exact'),
    (r'data analyst|business intelligence|bi analyst|analytics engineer', '21211', 'related'),
    (r'data engineer|database', '21223', 'related'),
    # Quality / testing
    (r'\bqa\b|quality (?:engineer|assurance)|sdet|software test|test(?:er| automation)', '22222', 'exact'),
    # Security
    (r'security|cyber', '21220', 'exact'),
    # Software
    (r'software engineer|devops|sre\b|site reliability|platform engineer|cloud engineer|tech lead|technical lead|staff engineer|principal engineer', '21231', 'exact'),
    (r'(?:rust|go|golang|python|java|node|ruby|php|scala|kotlin|swift|c\+\+|mobile|android|ios|backend|back.end|full.?stack|infrastructure|blockchain|solutions?|support|integration|systems?) (?:\w+ ){0,2}(?:engineer|developer)', '21231', 'related'),
    (r'(?:front.end|frontend|web) (?:engineer|developer)', '21234', 'exact'),
    (r'software developer|programmer|developer', '21232', 'exact'),
    (r'\bengineer\b', '21231', 'related'),
    # Product / design / people / content
    (r'product manager|product owner|program manager|project manager|business analyst|scrum', '21221', 'related'),
    (r'ux|ui designer|product designer|web designer', '21233', 'related'),
    (r'designer|illustrator|creative', '52120', 'related'),
    (r'recruiter|talent (?:partner|acquisition)|sourcer', '12101', 'related'),
    (r'accountant|accounting|bookkeeper|auditor', '11100', 'related'),
    (r'content (?:writer|marketer)|copywriter|technical writer|writer', '51111', 'related'),
    (r'marketing', '11202', 'related'),
]

_TITLE_RX = [(re.compile(p), c, q) for p, c, q in TITLE_TO_NOC]


def find_noc(title):
    title = str(title or '').lower()
    for rx, code, quality in _TITLE_RX:
        if rx.search(title):
            return code, quality
    return None, None

def verify_salary(row):
    r = dict(row)
    if (r.get('apply_url') == TRULIOO_URL and r.get('salary_min') == 102090
            and r.get('salary_max') == 123000 and r.get('salary_period') == 'year'):
        r['salary_currency'] = 'CAD'
        r['salary_currency_evidence'] = 'https://yubhub.co/job/senior-accountant-contract-4f2edb6b-059/'
    return r

def market_salary(db, row):
    """Yearly benchmark (min - max, CAD) for the closest occupation; None when unknown."""
    code, quality = find_noc(row.get('title'))
    if not code:
        return None
    s = get_wage_by_noc(code)
    if not s:
        return None
    lo, hi = round(s['min'] * HOURS_PER_YEAR), round(s['max'] * HOURS_PER_YEAR)
    return dict(minCad=lo, medianCad=None, maxCad=hi, currency='CAD', period='year',
                annualMinCad=lo, annualMedianCad=None, annualMaxCad=hi,
                source='Canada Job Bank / ESDC', dataYear=s.get('data_year'),
                occupationCode=s.get('occupation_code'), occupationTitle=s.get('occupation_title'),
                matchQuality=quality, geography='Canada', kind='occupational_benchmark')

def _money(v):
    return f"${v:,.0f}"

def salary_display(job, market):
    """One field the frontend can always render - never null.

    kind: 'advertised' (employer posted CAD salary)
          'market_estimate' (Job Bank benchmark for the closest occupation)
          'not_disclosed' (nothing reliable to show)
    """
    mn, mx = getattr(job, 'salary_min', None), getattr(job, 'salary_max', None)
    cur, per = getattr(job, 'salary_currency', None), getattr(job, 'salary_period', None)
    if cur == 'CAD' and (mn or mx):
        lo, hi = mn or mx, mx or mn
        text = f"{_money(lo)} - {_money(hi)} CAD / year" if lo != hi else f"{_money(lo)} CAD / year"
        return dict(kind='advertised', min=lo, max=hi, currency='CAD', period='year', text=text,
                    note='Advertised by employer')
    if market:
        lo, hi = market['annualMinCad'], market['annualMaxCad']
        rel = 'closest occupation' if market.get('matchQuality') == 'related' else 'same occupation'
        return dict(kind='market_estimate', min=lo, max=hi, median=None, currency='CAD', period='year',
                    text=f"~{_money(lo)} - {_money(hi)} CAD / year",
                    note=f"Estimate, not an employer offer: Job Bank {rel} '{market['occupationTitle']}' "
                         f"(NOC {market['occupationCode']}, {market.get('dataYear')}), hourly wage x {HOURS_PER_YEAR} h")
    return dict(kind='not_disclosed', min=None, max=None, currency='CAD', period=None,
                text='Salary not disclosed', note='No advertised salary and no matching occupation benchmark')