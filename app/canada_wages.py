# # """ESDC national hourly wages; local CSV snapshot, no salary table or key."""
# # import csv
# # import re
# # import math
# # from collections import Counter
# # from pathlib import Path
# # from functools import lru_cache
# # from app.config import settings

# # SOURCE = 'https://open.canada.ca/data/en/dataset/adad580f-76b0-4502-bd05-20c125de9116'
# # ROLE_MAP = [(r'cyber ?security|information security', '21220'), (r'data scien|machine learning engineer|ai engineer', '21211'), (r'quality assurance|software test|qa automation|automation tester', '22222'), (r'database administrator|database analyst', '21223'), (r'web developer|front ?end|react developer|angular developer', '21234'), (r'software engineer|devops engineer', '21231'), (r'python|backend developer|back end developer|software developer|java developer|full stack developer|programmer', '21232')]

# # def noc(role):
# #     for title in (role.get('role',''), role.get('search_title','')):
# #         for pattern, code in ROLE_MAP:
# #             if re.search(pattern, str(title).lower().replace('-', ' ')):
# #                 return code
# #     return None

# # def key(s):
# #     return re.sub(r'[^a-z0-9]', '', s.lower())

# # def normalize_noc(value):
# #     # Accept explicit five-digit NOC codes, spreadsheet decimal suffixes,
# #     # and labelled codes. Never truncate a different classification code.
# #     text = str(value).strip().strip("\"'").strip()
# #     match = re.fullmatch(r"(?:NOC(?:[_ -]?2021)?|CNP(?:[_ -]?2021)?)?[\s_:=-]*(\d{5})(?:[.,]0+)?", text, re.I)
# #     if match:
# #         return match.group(1)
# #     match = re.match(r"^(\d{5})(?:[.,]0+)?\s+[-–—:]\s+.+$", text)
# #     if match:
# #         return match.group(1)
# #     # Spreadsheet exports may omit the leading zero of management NOCs.
# #     match = re.fullmatch(r"(\d{4})(?:[.,]0+)?", text)
# #     return '0' + match.group(1) if match else None


# # def parse_csv(path):
# #     for encoding in ('utf-8-sig', 'cp1252'):
# #         try:
# #             with open(path, encoding=encoding, newline='') as f:
# #                 reader = csv.DictReader(f)
# #                 result = {}
# #                 rejected = Counter()
# #                 samples = []
# #                 for raw in reader:
# #                     r = {key(k): (v or '').strip() for k,v in raw.items() if k}
# #                     def pick(*names):
# #                         return next((r[n] for n in names if r.get(n)), '')
# #                     geo = pick('geography','geographytype','geographylevel','geotype','geographicarea','geographycode','geo','geog','geographytypecode')
# #                     name = pick('geographyname','geographynameen','regionname','regionnameen','geographicname','geographicnameen','geoname','geonameen','region','regionen','geographyenglish','geographydescriptionen','ername','nomre','ernamenomre')
# #                     prov = key(pick('prov', 'province'))
# #                     region = key(pick('ercodecodere', 'ercode'))
# #                     national = key(name) in ('canada', 'can', 'national', 'canadacanada') or key(geo) in ('can', 'canada', 'national')
# #                     if prov == 'nat' and region == 'er00':
# #                         national = True
# #                     if not national and not name and prov in ('ca','can','canada','00','0') and region in ('','0','00','0000','00000'):
# #                         national = True
# #                     if not national:
# #                         continue
# #                     # Explicit annual rows must never be labelled hourly.
# #                     flag = key(pick('annualwageflagsalaireannuel', 'annualwageflag'))
# #                     if flag not in ('','0','n','no','non','false','hourly','horaire'):
# #                         rejected['annual_or_unknown_flag'] += 1
# #                         continue
# #                     code = pick('noc','noccode','noc2021','noc2021code','noccnp','noccnpcode','noc5','noc2021cnp2021','noccnp2021','noc2021cnp','noccodecnpcode')
# #                     raw_code = code
# #                     code = normalize_noc(raw_code)
# #                     if not code:
# #                         rejected['invalid_noc'] += 1
# #                         if len(samples) < 8: samples.append(repr(raw_code))
# #                         continue
# #                     try:
# #                         vals = [float(pick(*aliases).replace('$','').replace(',','')) for aliases in [('lowwage','wage low'.replace(' ',''),'low','lowwagecad','wageslow','lowwagehourly','lowwagesalaireminium','lowwagesalaireminimum'),('medianwage','wagemedian','median','medianwagecad','wagesmedian','medianwagehourly','medianwagesalairemedian'),('highwage','wagehigh','high','highwagecad','wageshigh','highwagehourly','highwagesalairemaximal','highwagesalairemaximum')]]
# #                     except ValueError:
# #                         rejected['invalid_wage_number'] += 1
# #                         continue
# #                     if not all(math.isfinite(x) for x in vals) or not 0 < vals[0] <= vals[1] <= vals[2] <= 1000:
# #                         rejected['invalid_wage_range'] += 1
# #                         continue
# #                     result[code] = (vals, pick('noctitleen','noctitle','nocnameen','occupationtitle','occupation','occupationtitleen','noclabelen','noctitleeng') or code)
# #                 if not result:
# #                     raise ValueError('No national hourly NOC wages found; inspect CSV headers: '+str(reader.fieldnames)+'; rejection counts: '+str(dict(rejected))+'; example rejected NOC codes: '+str(samples))
# #                 return result
# #         except UnicodeDecodeError:
# #             continue
# #     raise ValueError('Unsupported CSV encoding')

# # @lru_cache(maxsize=2)
# # def _load(path, mtime):
# #     return parse_csv(path)

# # def get_salaries(db, roles):
# #     try:
# #         path = Path(settings.CANADA_WAGE_FILE)
# #         data = _load(str(path), path.stat().st_mtime_ns)
# #     except (OSError, ValueError):
# #         return [[] for _ in roles], 'unavailable'
# #     try: year=int(path.with_suffix(".year").read_text())
# #     except (OSError, ValueError): year=None
# #     result=[]
# #     for role in roles:
# #         code=noc(role)
# #         if code not in data:
# #             result.append([]); continue
# #         (low,median,high),title=data[code]
# #         # Do not mislabel occupational quantiles as experience-specific observations.
# #         result.append([dict(level='occupational', experience='All experience levels', job_title=role['role'], min=low, max=high, median=median, occupation_code=code, occupation_title=title, data_year=year)])
# #     count=sum(bool(x) for x in result)
# #     return result, 'ok' if count and count==len(roles) else 'partial' if count else 'unavailable'

# """ESDC national hourly wages; local CSV snapshot, no salary table or key."""
# import csv
# import re
# import math
# from collections import Counter
# from pathlib import Path
# from functools import lru_cache
# from app.config import settings

# SOURCE = 'https://open.canada.ca/data/en/dataset/adad580f-76b0-4502-bd05-20c125de9116'
# ROLE_MAP = [(r'cyber ?security|information security', '21220'), (r'data scien|machine learning engineer|ai engineer', '21211'), (r'quality assurance|software test|qa automation|automation tester', '22222'), (r'database administrator|database analyst', '21223'), (r'web developer|front ?end|react developer|angular developer', '21234'), (r'software engineer|devops engineer', '21231'), (r'python|backend developer|back end developer|software developer|java developer|full stack developer|programmer', '21232')]

# def noc(role):
#     for title in (role.get('role',''), role.get('search_title','')):
#         for pattern, code in ROLE_MAP:
#             if re.search(pattern, str(title).lower().replace('-', ' ')):
#                 return code
#     return None

# def key(s):
#     return re.sub(r'[^a-z0-9]', '', s.lower())

# def normalize_noc(value):
#     # Accept explicit five-digit NOC codes, spreadsheet decimal suffixes,
#     # and labelled codes. Never truncate a different classification code.
#     text = str(value).strip().strip("\"'").strip()
#     match = re.fullmatch(r"(?:NOC(?:[_ -]?2021)?|CNP(?:[_ -]?2021)?)?[\s_:=-]*(\d{5})(?:[.,]0+)?", text, re.I)
#     if match:
#         return match.group(1)
#     match = re.match(r"^(\d{5})(?:[.,]0+)?\s+[-–—:]\s+.+$", text)
#     if match:
#         return match.group(1)
#     # Spreadsheet exports may omit the leading zero of management NOCs.
#     match = re.fullmatch(r"(\d{4})(?:[.,]0+)?", text)
#     return '0' + match.group(1) if match else None


# def parse_csv(path):
#     for encoding in ('utf-8-sig', 'cp1252'):
#         try:
#             with open(path, encoding=encoding, newline='') as f:
#                 reader = csv.DictReader(f)
#                 result = {}
#                 rejected = Counter()
#                 samples = []
#                 for raw in reader:
#                     r = {key(k): (v or '').strip() for k,v in raw.items() if k}
#                     def pick(*names):
#                         return next((r[n] for n in names if r.get(n)), '')
#                     geo = pick('geography','geographytype','geographylevel','geotype','geographicarea','geographycode','geo','geog','geographytypecode')
#                     name = pick('geographyname','geographynameen','regionname','regionnameen','geographicname','geographicnameen','geoname','geonameen','region','regionen','geographyenglish','geographydescriptionen','ername','nomre','ernamenomre')
#                     prov = key(pick('prov', 'province'))
#                     region = key(pick('ercodecodere', 'ercode'))
#                     national = key(name) in ('canada', 'can', 'national', 'canadacanada') or key(geo) in ('can', 'canada', 'national')
#                     if prov == 'nat' and region == 'er00':
#                         national = True
#                     if not national and not name and prov in ('ca','can','canada','00','0') and region in ('','0','00','0000','00000'):
#                         national = True
#                     if not national:
#                         continue
#                     # Explicit annual rows must never be labelled hourly.
#                     flag = key(pick('annualwageflagsalaireannuel', 'annualwageflag'))
#                     if flag not in ('','0','n','no','non','false','hourly','horaire'):
#                         rejected['annual_or_unknown_flag'] += 1
#                         continue
#                     code = pick('noc','noccode','noc2021','noc2021code','noccnp','noccnpcode','noc5','noc2021cnp2021','noccnp2021','noc2021cnp','noccodecnpcode')
#                     raw_code = code
#                     code = normalize_noc(raw_code)
#                     if not code:
#                         rejected['invalid_noc'] += 1
#                         if len(samples) < 8: samples.append(repr(raw_code))
#                         continue
#                     try:
#                         vals = [float(pick(*aliases).replace('$','').replace(',','')) for aliases in [('lowwage','wage low'.replace(' ',''),'low','lowwagecad','wageslow','lowwagehourly','lowwagesalaireminium','lowwagesalaireminimum'),('medianwage','wagemedian','median','medianwagecad','wagesmedian','medianwagehourly','medianwagesalairemedian'),('highwage','wagehigh','high','highwagecad','wageshigh','highwagehourly','highwagesalairemaximal','highwagesalairemaximum')]]
#                     except ValueError:
#                         rejected['invalid_wage_number'] += 1
#                         continue
#                     if not all(math.isfinite(x) for x in vals) or not 0 < vals[0] <= vals[1] <= vals[2] <= 1000:
#                         rejected['invalid_wage_range'] += 1
#                         continue
#                     result[code] = (vals, pick('noctitleen','noctitle','nocnameen','occupationtitle','occupation','occupationtitleen','noclabelen','noctitleeng') or code)
#                 if not result:
#                     raise ValueError('No national hourly NOC wages found; inspect CSV headers: '+str(reader.fieldnames)+'; rejection counts: '+str(dict(rejected))+'; example rejected NOC codes: '+str(samples))
#                 return result
#         except UnicodeDecodeError:
#             continue
#     raise ValueError('Unsupported CSV encoding')

# @lru_cache(maxsize=2)
# def _load(path, mtime):
#     return parse_csv(path)

# def get_salaries(db, roles):
#     try:
#         path = Path(settings.CANADA_WAGE_FILE)
#         data = _load(str(path), path.stat().st_mtime_ns)
#     except (OSError, ValueError):
#         return [[] for _ in roles], 'unavailable'
#     try: year=int(path.with_suffix(".year").read_text())
#     except (OSError, ValueError): year=None
#     result=[]
#     for role in roles:
#         code=noc(role)
#         if code not in data:
#             result.append([]); continue
#         (low,median,high),title=data[code]
#         # Do not mislabel occupational quantiles as experience-specific observations.
#         result.append([dict(level='occupational', experience='All experience levels', job_title=role['role'], min=low, max=high, median=median, occupation_code=code, occupation_title=title, data_year=year)])
#     count=sum(bool(x) for x in result)
#     return result, 'ok' if count and count==len(roles) else 'partial' if count else 'unavailable'

# def get_wage_by_noc(code):
#     """Return national hourly wage dict for a 5-digit NOC code, or None."""
#     try:
#         path = Path(settings.CANADA_WAGE_FILE)
#         data = _load(str(path), path.stat().st_mtime_ns)
#     except (OSError, ValueError):
#         return None
#     if code not in data:
#         return None
#     (low, median, high), title = data[code]
#     try: year = int(path.with_suffix(".year").read_text())
#     except (OSError, ValueError): year = settings.CANADA_WAGE_YEAR
#     return dict(min=low, median=median, max=high, occupation_code=code, occupation_title=title, data_year=year)

"""ESDC national wages; local CSV snapshot, no salary table or key.

The CSV holds HOURLY wages. Everything the API shows is converted to YEARLY (hourly x 2080 h),
only the minimum and the maximum are exposed.
"""
import csv
import re
import math
from collections import Counter
from pathlib import Path
from functools import lru_cache
from app.config import settings

HOURS_PER_YEAR = 2080  # 40 h x 52 weeks


def to_year(hourly):
    """Hourly wage -> yearly amount (whole dollars)."""
    return round(float(hourly) * HOURS_PER_YEAR)


SOURCE = 'https://open.canada.ca/data/en/dataset/adad580f-76b0-4502-bd05-20c125de9116'
ROLE_MAP = [(r'cyber ?security|information security', '21220'), (r'data scien|machine learning engineer|ai engineer', '21211'), (r'quality assurance|software test|qa automation|automation tester', '22222'), (r'database administrator|database analyst', '21223'), (r'web developer|front ?end|react developer|angular developer', '21234'), (r'software engineer|devops engineer', '21231'), (r'python|backend developer|back end developer|software developer|java developer|full stack developer|programmer', '21232')]

_ROLE_RX = [(re.compile(p), c) for p, c in ROLE_MAP]


def noc(role):
    for title in (role.get('role',''), role.get('search_title','')):
        text = str(title).lower().replace('-', ' ')
        for rx, code in _ROLE_RX:
            if rx.search(text):
                return code
    return None

def key(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

def normalize_noc(value):
    # Accept explicit five-digit NOC codes, spreadsheet decimal suffixes,
    # and labelled codes. Never truncate a different classification code.
    text = str(value).strip().strip("\"'").strip()
    match = re.fullmatch(r"(?:NOC(?:[_ -]?2021)?|CNP(?:[_ -]?2021)?)?[\s_:=-]*(\d{5})(?:[.,]0+)?", text, re.I)
    if match:
        return match.group(1)
    match = re.match(r"^(\d{5})(?:[.,]0+)?\s+[-–—:]\s+.+$", text)
    if match:
        return match.group(1)
    # Spreadsheet exports may omit the leading zero of management NOCs.
    match = re.fullmatch(r"(\d{4})(?:[.,]0+)?", text)
    return '0' + match.group(1) if match else None


def parse_csv(path):
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            with open(path, encoding=encoding, newline='') as f:
                reader = csv.DictReader(f)
                result = {}
                rejected = Counter()
                samples = []
                for raw in reader:
                    r = {key(k): (v or '').strip() for k,v in raw.items() if k}
                    def pick(*names):
                        return next((r[n] for n in names if r.get(n)), '')
                    geo = pick('geography','geographytype','geographylevel','geotype','geographicarea','geographycode','geo','geog','geographytypecode')
                    name = pick('geographyname','geographynameen','regionname','regionnameen','geographicname','geographicnameen','geoname','geonameen','region','regionen','geographyenglish','geographydescriptionen','ername','nomre','ernamenomre')
                    prov = key(pick('prov', 'province'))
                    region = key(pick('ercodecodere', 'ercode'))
                    national = key(name) in ('canada', 'can', 'national', 'canadacanada') or key(geo) in ('can', 'canada', 'national')
                    if prov == 'nat' and region == 'er00':
                        national = True
                    if not national and not name and prov in ('ca','can','canada','00','0') and region in ('','0','00','0000','00000'):
                        national = True
                    if not national:
                        continue
                    # Explicit annual rows must never be labelled hourly.
                    flag = key(pick('annualwageflagsalaireannuel', 'annualwageflag'))
                    if flag not in ('','0','n','no','non','false','hourly','horaire'):
                        rejected['annual_or_unknown_flag'] += 1
                        continue
                    code = pick('noc','noccode','noc2021','noc2021code','noccnp','noccnpcode','noc5','noc2021cnp2021','noccnp2021','noc2021cnp','noccodecnpcode')
                    raw_code = code
                    code = normalize_noc(raw_code)
                    if not code:
                        rejected['invalid_noc'] += 1
                        if len(samples) < 8: samples.append(repr(raw_code))
                        continue
                    try:
                        vals = [float(pick(*aliases).replace('$','').replace(',','')) for aliases in [('lowwage','wage low'.replace(' ',''),'low','lowwagecad','wageslow','lowwagehourly','lowwagesalaireminium','lowwagesalaireminimum'),('medianwage','wagemedian','median','medianwagecad','wagesmedian','medianwagehourly','medianwagesalairemedian'),('highwage','wagehigh','high','highwagecad','wageshigh','highwagehourly','highwagesalairemaximal','highwagesalairemaximum')]]
                    except ValueError:
                        rejected['invalid_wage_number'] += 1
                        continue
                    if not all(math.isfinite(x) for x in vals) or not 0 < vals[0] <= vals[1] <= vals[2] <= 1000:
                        rejected['invalid_wage_range'] += 1
                        continue
                    result[code] = (vals, pick('noctitleen','noctitle','nocnameen','occupationtitle','occupation','occupationtitleen','noclabelen','noctitleeng') or code)
                if not result:
                    raise ValueError('No national hourly NOC wages found; inspect CSV headers: '+str(reader.fieldnames)+'; rejection counts: '+str(dict(rejected))+'; example rejected NOC codes: '+str(samples))
                return result
        except UnicodeDecodeError:
            continue
    raise ValueError('Unsupported CSV encoding')

@lru_cache(maxsize=2)
def _load(path, mtime):
    return parse_csv(path)


@lru_cache(maxsize=2)
def _year_of(path, mtime):
    try:
        return int(Path(path).with_suffix(".year").read_text())
    except (OSError, ValueError):
        return None


def _data():
    """(wage table, data year). The 18 MB CSV is parsed once per process / file change."""
    path = Path(settings.CANADA_WAGE_FILE)
    mtime = path.stat().st_mtime_ns
    return _load(str(path), mtime), _year_of(str(path), mtime)


def warm():
    """Parse the wage file at start-up so the first student request is not slow."""
    try:
        _data()
    except (OSError, ValueError):
        pass


def get_salaries(db, roles):
    """One occupational salary band per role. min / max are YEARLY (CAD)."""
    try:
        data, year = _data()
    except (OSError, ValueError):
        return [[] for _ in roles], 'unavailable'
    result = []
    for role in roles:
        code = noc(role)
        if code not in data:
            result.append([])
            continue
        (low, _median, high), title = data[code]
        # Do not mislabel occupational quantiles as experience-specific observations.
        result.append([dict(level='occupational', experience='All experience levels',
                            job_title=role['role'], min=to_year(low), max=to_year(high),
                            median=None, occupation_code=code, occupation_title=title,
                            data_year=year)])
    count = sum(bool(x) for x in result)
    return result, 'ok' if count and count == len(roles) else 'partial' if count else 'unavailable'


def get_wage_by_noc(code):
    """National wage for a 5-digit NOC code, or None. Values are the raw HOURLY wages
    (job_salary.py converts them to yearly)."""
    try:
        data, year = _data()
    except (OSError, ValueError):
        return None
    if code not in data:
        return None
    (low, median, high), title = data[code]
    return dict(min=low, median=median, max=high, occupation_code=code, occupation_title=title,
                data_year=year if year is not None else settings.CANADA_WAGE_YEAR)