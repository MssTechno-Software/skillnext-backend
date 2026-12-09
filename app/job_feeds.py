# """Scheduled public feed snapshots. HTTP is used only by the refresh script."""
# from datetime import datetime, timedelta, timezone
# from email.utils import parsedate_to_datetime
# from html import unescape
# from urllib.parse import urlparse
# import hashlib
# import os
# import re
# import time
# import httpx
# from defusedxml import ElementTree as ET
# from app.config import settings
# from app.career_providers import CareerCache

# YUBHUB_URL='https://feeds.yubhub.co/facet/country/canada.json'
# # Tried in order; the first one that works is used. RSS is a fallback when the JSON endpoint returns HTTP 500.
# YUBHUB_FALLBACK_URLS=['https://feeds.yubhub.co/facet/country/canada.rss']
# JOBICY_URL='https://jobicy.com/jobs/feed'
# JOBICY_JSON_URL='https://jobicy.com/api/jobs'
# from app.job_salary import verify_salary

# # ---- Tunables (override in .env) -------------------------------------------
# # Jobicy's API returns at most 100 jobs per request, so we make one request per
# # industry (plus one with no industry) and merge. Add/remove slugs as you like.
# JOBICY_COUNT=min(int(os.getenv('JOBICY_COUNT','100')),100)
# JOBICY_INDUSTRIES=[x.strip() for x in os.getenv('JOBICY_INDUSTRIES','dev,devops-sysadmin,engineering,data-science,marketing,sales,supporting,business,management,hr,finance,legal,design-multimedia,copywriting,admin,seller').split(',') if x.strip()]
# JOBICY_DELAY=float(os.getenv('JOBICY_DELAY_SECONDS','1.5'))   # be polite to the API
# FEED_MAX_BYTES=int(os.getenv('FEED_MAX_BYTES',str(60_000_000)))
# # YubHub URL is already a Canada-only feed, so we trust it instead of re-filtering.
# YUBHUB_TRUST_COUNTRY_FEED=os.getenv('YUBHUB_TRUST_COUNTRY_FEED','true').lower()=='true'

# def clean(v, limit=300):
#     return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]*>', ' ', str(v or '')))).strip()[:limit] or None

# def parsed_date(v):
#     try:
#         d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
#     except (ValueError,TypeError):
#         try: d=parsedate_to_datetime(str(v))
#         except (ValueError,TypeError): return None
#     return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)

# def safe_url(v):
#     if not isinstance(v,str): return None
#     u=urlparse(v)
#     return v if u.scheme=='https' and u.hostname and not u.username and not u.password else None

# def row(provider,title,company,location,url,description=None,date=None,employment=None,remote=None,mode=None,expires=None):
#     url=safe_url(url); title=clean(title,200)
#     if not url or not title: return None
#     posted=parsed_date(date); expiry=parsed_date(expires)
#     if expiry and expiry<=datetime.now(timezone.utc): return None
#     return dict(id=provider+':'+hashlib.sha256(url.encode()).hexdigest()[:24],title=title,company=clean(company,200),location=clean(location,200),description=clean(description),posted_at=posted.isoformat() if posted else None,apply_url=url,source={'yubhub':'YubHub','jobicy':'Jobicy','jobbank':'Canada Job Bank'}[provider],employment_type=clean(employment,100),remote=remote,work_mode=mode,salary_min=None,salary_max=None,salary_currency=None,salary_period=None,tags=None,expires_at=expiry.isoformat() if expiry else None)

# def normalize_yubhub(payload):
#     if isinstance(payload,dict):
#         payload=next((payload[k] for k in ('jobs','@graph','items','data','itemListElement') if isinstance(payload.get(k),list)),None)
#     if not isinstance(payload,list): raise ValueError('Unsupported YubHub JSON structure')
#     rows=[]
#     for item in payload:
#         if not isinstance(item,dict): continue
#         j=item.get('item',item)
#         if not isinstance(j,dict): continue
#         org=j.get('hiringOrganization') or {}; org=org.get('name') if isinstance(org,dict) else org
#         locations=j.get('jobLocation') or []; locations=locations if isinstance(locations,list) else [locations]
#         loc=[]
#         for x in locations:
#             a=x.get('address',x) if isinstance(x,dict) else x
#             if isinstance(a,dict):
#                 country=a.get('addressCountry'); country=country.get('name') if isinstance(country,dict) else country
#                 loc.append(', '.join(str(v) for v in (a.get('addressLocality'),a.get('addressRegion'),country) if v))
#             elif isinstance(a,str): loc.append(a)
#         mode=str(j.get('workArrangement') or j.get('jobLocationType') or '').lower()
#         mode={'telecommute':'remote','remote':'remote','hybrid':'hybrid','onsite':'onsite','on-site':'onsite'}.get(mode)
#         emp=j.get('employmentType'); emp=', '.join(map(str,emp)) if isinstance(emp,list) else emp
#         r=row('yubhub',j.get('title') or j.get('name'),org or j.get('company'),'; '.join(loc) or j.get('location') or 'Canada',j.get('url') or j.get('applyUrl'),j.get('description'),j.get('datePosted'),emp,True if mode=='remote' else False if mode=='onsite' else None,mode,j.get('validThrough'))
#         if r:
#             salary=j.get('baseSalary') or {}
#             if isinstance(salary,dict):
#                 value=salary.get('value') or {}
#                 if isinstance(value,dict):
#                     currency=salary.get('currency')
#                     unit=str(value.get('unitText') or '').upper()
#                     period={'YEAR':'year','HOUR':'hour','MONTH':'month','WEEK':'week'}.get(unit)
#                     if currency and period:
#                         def num(v):
#                             try:
#                                 v=float(v)
#                                 return v if 0<v<10_000_000 else None
#                             except (ValueError,TypeError): return None
#                         r.update(salary_currency=str(currency).upper(),salary_period=period,salary_min=num(value.get('minValue',value.get('value'))),salary_max=num(value.get('maxValue',value.get('value'))))
#             rows.append(verify_salary(r))
#     if payload and not rows: raise ValueError('No usable YubHub jobs')
#     return rows

# def normalize_xml(content,provider):
#     root=ET.fromstring(content)
#     rows=[]
#     for item in root.iter():
#         if item.tag.split('}')[-1].lower() not in ('item','entry','job','jobposting'): continue
#         fields={c.tag.split('}')[-1].lower(): (c.text or '').strip() for c in item}
#         def pick(*keys): return next((fields[k] for k in keys if fields.get(k)),None)
#         url=pick('link','url','applyurl','apply_url')
#         if not url:
#             url=next((c.attrib.get('href') for c in item if c.tag.split('}')[-1]=='link' and c.attrib.get('href')),None)
#         loc=pick('location','jobgeo','geo','region','city')
#         if provider=='jobicy' and not loc:
#             # A Canada-filtered RSS request is not assumed to prove eligibility.
#             loc=pick('joblocation','job_location','country')
#         mode='remote' if provider=='jobicy' else {'remote':'remote','hybrid':'hybrid','onsite':'onsite','on-site':'onsite'}.get(str(pick('workmode','workarrangement','joblocationtype')).lower())
#         r=row(provider,pick('title','jobtitle'),pick('company','companyname','employer','hiringorganization'),loc,url,pick('description','summary','content'),pick('pubdate','published','dateposted','updated'),pick('employmenttype','jobtype'),True if mode=='remote' else False if mode=='onsite' else None,mode,pick('validthrough','expirationdate'))
#         if r: rows.append(r)
#     return rows

# def normalize_jobicy_json(payload):
#     items = payload.get('jobs') if isinstance(payload, dict) else None
#     if not isinstance(items, list): raise ValueError('Unsupported Jobicy JSON structure')
#     rows = []
#     for j in items:
#         if not isinstance(j, dict): continue
#         def join(v): return ', '.join(map(str,v)) if isinstance(v,list) else v
#         r = row('jobicy',j.get('jobTitle'),j.get('companyName'),join(j.get('jobGeo')),j.get('url'),j.get('jobDescription') or j.get('jobExcerpt'),j.get('pubDate'),join(j.get('jobType')),True,'remote')
#         if not r: continue
#         cur = str(j.get('salaryCurrency') or '').upper().strip()
#         period = {'annual':'year','yearly':'year','year':'year','hourly':'hour','hour':'hour','monthly':'month','month':'month','weekly':'week','week':'week','daily':'day','day':'day'}.get(str(j.get('salaryPeriod') or '').lower())
#         def num(v):
#             try:
#                 n=float(v); return n if 0<n<10000000 else None
#             except (ValueError,TypeError): return None
#         lo,hi=num(j.get('salaryMin')),num(j.get('salaryMax'))
#         if re.fullmatch(r'[A-Z]{3}',cur) and period and (lo is not None or hi is not None) and (lo is None or hi is None or lo<=hi):
#             r.update(salary_currency=cur,salary_period=period,salary_min=lo,salary_max=hi)
#         rows.append(r)
#     return rows

# CANADA_RE=re.compile(r"\b(canada|ontario|quebec|québec|british columbia|alberta|manitoba|saskatchewan|nova scotia|new brunswick|newfoundland|labrador|prince edward island|yukon|nunavut|northwest territories|toronto|vancouver|montreal|montréal|ottawa|calgary|edmonton|winnipeg|mississauga|brampton|hamilton|kitchener|waterloo|halifax|regina|saskatoon|quebec city|laval|markham|vaughan|burnaby|richmond hill|oakville|burlington|guelph|kelowna|fredericton|moncton|gatineau|sherbrooke|barrie|oshawa)\b|,\s*(on|qc|bc|ab|mb|sk|ns|nb|nl|pe|pei|yt|nt|nu)\b",re.I)

# def matches_canada(r):
#     loc=(r.get('location') or '').lower()
#     return loc.strip() in ('ca','can') or loc.endswith(', ca') or bool(CANADA_RE.search(loc)) or (r.get('remote') is True and loc.strip() in ('worldwide','anywhere','global','remote worldwide','anywhere in the world'))

# def _fetch(client,url,params=None,attempts=4):
#     """GET with retries: provider 5xx/429/timeouts are often temporary."""
#     last=None
#     for i in range(attempts):
#         try:
#             with client.stream('GET',url,params=params,headers={'Accept':'application/json, application/xml, text/xml, */*'}) as response:
#                 if response.status_code in (429,500,502,503,504):
#                     last=httpx.HTTPStatusError(f'HTTP {response.status_code}',request=response.request,response=response)
#                 else:
#                     response.raise_for_status(); chunks=[]; size=0
#                     for chunk in response.iter_bytes():
#                         size+=len(chunk)
#                         if size>FEED_MAX_BYTES: raise ValueError('Feed exceeds size limit')
#                         chunks.append(chunk)
#                     return b''.join(chunks)
#         except (httpx.TransportError,httpx.TimeoutException) as exc:
#             last=exc
#         wait=5*(2**i)
#         print(f'[fetch] {url} attempt {i+1}/{attempts} failed ({type(last).__name__}: {last}); retrying in {wait}s')
#         time.sleep(wait)
#     raise last

# def refresh(db,provider):
#     import json
#     url={'yubhub':YUBHUB_URL,'jobicy':JOBICY_URL,'jobbank':settings.JOBBANK_XML_URL}[provider]
#     if not safe_url(url): raise ValueError('HTTPS feed URL required')
#     trusted=set()   # ids already filtered to Canada by the provider itself
#     with httpx.Client(timeout=60,follow_redirects=True) as client:
#         if provider=='yubhub':
#             rows=None
#             for u in [url]+YUBHUB_FALLBACK_URLS:
#                 try:
#                     content=_fetch(client,u)
#                     rows=normalize_yubhub(json.loads(content)) if u.endswith('.json') else normalize_xml(content,"yubhub")
#                     print(f'[yubhub] loaded from {u}')
#                     break
#                 except (httpx.HTTPError,ValueError,TypeError) as exc:
#                     print(f'[yubhub] {u} failed: {type(exc).__name__} {exc}')
#             if rows is None: raise ValueError('All YubHub feed URLs failed; keeping previous snapshot')
#             if YUBHUB_TRUST_COUNTRY_FEED: trusted.update(r['id'] for r in rows)
#         else:
#             content=_fetch(client,url,{'geo':'canada'} if provider=='jobicy' else None)
#             rows=normalize_xml(content,provider)
#         print(f'[{provider}] main feed rows: {len(rows)}')

#         if provider=='jobicy':
#             # One call per industry (+ one unfiltered) because each call is capped at 100 jobs.
#             merged={r['id']:r for r in rows}
#             for industry in [None]+JOBICY_INDUSTRIES:
#                 params={'geo':'canada','count':JOBICY_COUNT}
#                 if industry: params['industry']=industry
#                 try:
#                     extra=normalize_jobicy_json(json.loads(_fetch(client,JOBICY_JSON_URL,params)))
#                 except (httpx.HTTPError,ValueError,TypeError) as exc:
#                     print(f'[jobicy] industry={industry or "all"} skipped: {type(exc).__name__}')
#                     time.sleep(JOBICY_DELAY); continue
#                 new=0
#                 for r in extra:
#                     trusted.add(r['id'])          # API already filtered with geo=canada
#                     if r['id'] not in merged: merged[r['id']]=r; new+=1
#                     elif r.get('salary_currency'):
#                         merged[r['id']].update({k:r[k] for k in ('salary_currency','salary_period','salary_min','salary_max')})
#                 print(f'[jobicy] industry={industry or "all"}: {len(extra)} returned, {new} new')
#                 time.sleep(JOBICY_DELAY)
#             rows=list(merged.values())

#     if not rows: raise ValueError('Empty or unrecognized feed; keeping previous snapshot')
#     before=len({r['id'] for r in rows})
#     rows=list({r['id']:r for r in rows if r['id'] in trusted or matches_canada(r)}.values())
#     print(f'[{provider}] unique: {before}, kept after Canada check: {len(rows)}')
#     if not rows: raise ValueError('No confirmed Canada eligible rows')
#     ttl={'yubhub':168,'jobicy':4,'jobbank':24}[provider]
#     db.merge(CareerCache(key='canadafeed:v2:'+provider,value=rows,expires_at=datetime.now(timezone.utc)+timedelta(hours=ttl)))
#     db.commit(); return len(rows)

# def get_feed(db,provider,scope):
#     hit=db.get(CareerCache,'canadafeed:v2:'+provider)
#     if hit is None: raise ValueError('Initial synchronization required')
#     now=datetime.now(timezone.utc)
#     expiry=hit.expires_at if hit.expires_at.tzinfo else hit.expires_at.replace(tzinfo=timezone.utc)
#     if expiry<=now: raise ValueError('Snapshot expired; refresh required')
#     return [r for r in hit.value if not parsed_date(r.get('expires_at')) or parsed_date(r['expires_at'])>now]

"""Scheduled public feed snapshots. HTTP is used only by the refresh script."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlparse
import hashlib
import os
import re
import time
import httpx
from defusedxml import ElementTree as ET
from app.config import settings
from app.career_providers import CareerCache

YUBHUB_URL='https://feeds.yubhub.co/facet/country/canada.json'
# Tried in order; the first one that works is used. RSS is a fallback when the JSON endpoint returns HTTP 500.
YUBHUB_FALLBACK_URLS=['https://feeds.yubhub.co/facet/country/canada.rss']
JOBICY_URL='https://jobicy.com/jobs/feed'
JOBICY_JSON_URL='https://jobicy.com/api/jobs'
from app.job_salary import verify_salary

# ---- Tunables (override in .env) -------------------------------------------
# Jobicy's API returns at most 100 jobs per request, so we make one request per
# industry (plus one with no industry) and merge. Add/remove slugs as you like.
JOBICY_COUNT=min(int(os.getenv('JOBICY_COUNT','100')),100)
JOBICY_INDUSTRIES=[x.strip() for x in os.getenv('JOBICY_INDUSTRIES','dev,devops-sysadmin,engineering,data-science,marketing,sales,supporting,business,management,hr,finance,legal,design-multimedia,copywriting,admin,seller').split(',') if x.strip()]
JOBICY_DELAY=float(os.getenv('JOBICY_DELAY_SECONDS','1.5'))   # be polite to the API
FEED_MAX_BYTES=int(os.getenv('FEED_MAX_BYTES',str(60_000_000)))
# YubHub URL is already a Canada-only feed, so we trust it instead of re-filtering.
YUBHUB_TRUST_COUNTRY_FEED=os.getenv('YUBHUB_TRUST_COUNTRY_FEED','true').lower()=='true'

def clean(v, limit=300):
    return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]*>', ' ', str(v or '')))).strip()[:limit] or None

def parsed_date(v):
    try:
        d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
    except (ValueError,TypeError):
        try: d=parsedate_to_datetime(str(v))
        except (ValueError,TypeError): return None
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)

def safe_url(v):
    if not isinstance(v,str): return None
    u=urlparse(v)
    return v if u.scheme=='https' and u.hostname and not u.username and not u.password else None

def row(provider,title,company,location,url,description=None,date=None,employment=None,remote=None,mode=None,expires=None):
    url=safe_url(url); title=clean(title,200)
    if not url or not title: return None
    posted=parsed_date(date); expiry=parsed_date(expires)
    if expiry and expiry<=datetime.now(timezone.utc): return None
    return dict(id=provider+':'+hashlib.sha256(url.encode()).hexdigest()[:24],title=title,company=clean(company,200),location=clean(location,200),description=clean(description),posted_at=posted.isoformat() if posted else None,apply_url=url,source={'yubhub':'YubHub','jobicy':'Jobicy','jobbank':'Canada Job Bank'}[provider],employment_type=clean(employment,100),remote=remote,work_mode=mode,salary_min=None,salary_max=None,salary_currency=None,salary_period=None,tags=None,expires_at=expiry.isoformat() if expiry else None)

def normalize_yubhub(payload):
    if isinstance(payload,dict):
        payload=next((payload[k] for k in ('jobs','@graph','items','data','itemListElement') if isinstance(payload.get(k),list)),None)
    if not isinstance(payload,list): raise ValueError('Unsupported YubHub JSON structure')
    rows=[]
    for item in payload:
        if not isinstance(item,dict): continue
        j=item.get('item',item)
        if not isinstance(j,dict): continue
        org=j.get('hiringOrganization') or {}; org=org.get('name') if isinstance(org,dict) else org
        locations=j.get('jobLocation') or []; locations=locations if isinstance(locations,list) else [locations]
        loc=[]
        for x in locations:
            a=x.get('address',x) if isinstance(x,dict) else x
            if isinstance(a,dict):
                country=a.get('addressCountry'); country=country.get('name') if isinstance(country,dict) else country
                loc.append(', '.join(str(v) for v in (a.get('addressLocality'),a.get('addressRegion'),country) if v))
            elif isinstance(a,str): loc.append(a)
        mode=str(j.get('workArrangement') or j.get('jobLocationType') or '').lower()
        mode={'telecommute':'remote','remote':'remote','hybrid':'hybrid','onsite':'onsite','on-site':'onsite'}.get(mode)
        emp=j.get('employmentType'); emp=', '.join(map(str,emp)) if isinstance(emp,list) else emp
        r=row('yubhub',j.get('title') or j.get('name'),org or j.get('company'),'; '.join(loc) or j.get('location') or 'Canada',j.get('url') or j.get('applyUrl'),j.get('description'),j.get('datePosted'),emp,True if mode=='remote' else False if mode=='onsite' else None,mode,j.get('validThrough'))
        if r:
            salary=j.get('baseSalary') or {}
            if isinstance(salary,dict):
                value=salary.get('value') or {}
                if isinstance(value,dict):
                    currency=salary.get('currency')
                    unit=str(value.get('unitText') or '').upper()
                    period={'YEAR':'year','HOUR':'hour','MONTH':'month','WEEK':'week'}.get(unit)
                    if currency and period:
                        def num(v):
                            try:
                                v=float(v)
                                return v if 0<v<10_000_000 else None
                            except (ValueError,TypeError): return None
                        r.update(salary_currency=str(currency).upper(),salary_period=period,salary_min=num(value.get('minValue',value.get('value'))),salary_max=num(value.get('maxValue',value.get('value'))))
            rows.append(verify_salary(r))
    if payload and not rows: raise ValueError('No usable YubHub jobs')
    return rows

def normalize_xml(content,provider):
    root=ET.fromstring(content)
    rows=[]
    for item in root.iter():
        if item.tag.split('}')[-1].lower() not in ('item','entry','job','jobposting'): continue
        fields={c.tag.split('}')[-1].lower(): (c.text or '').strip() for c in item}
        def pick(*keys): return next((fields[k] for k in keys if fields.get(k)),None)
        url=pick('link','url','applyurl','apply_url')
        if not url:
            url=next((c.attrib.get('href') for c in item if c.tag.split('}')[-1]=='link' and c.attrib.get('href')),None)
        loc=pick('location','jobgeo','geo','region','city')
        if provider=='jobicy' and not loc:
            # A Canada-filtered RSS request is not assumed to prove eligibility.
            loc=pick('joblocation','job_location','country')
        mode='remote' if provider=='jobicy' else {'remote':'remote','hybrid':'hybrid','onsite':'onsite','on-site':'onsite'}.get(str(pick('workmode','workarrangement','joblocationtype')).lower())
        r=row(provider,pick('title','jobtitle'),pick('company','companyname','employer','hiringorganization'),loc,url,pick('description','summary','content'),pick('pubdate','published','dateposted','updated'),pick('employmenttype','jobtype'),True if mode=='remote' else False if mode=='onsite' else None,mode,pick('validthrough','expirationdate'))
        if r: rows.append(r)
    return rows

def normalize_jobicy_json(payload):
    items = payload.get('jobs') if isinstance(payload, dict) else None
    if not isinstance(items, list): raise ValueError('Unsupported Jobicy JSON structure')
    rows = []
    for j in items:
        if not isinstance(j, dict): continue
        def join(v): return ', '.join(map(str,v)) if isinstance(v,list) else v
        r = row('jobicy',j.get('jobTitle'),j.get('companyName'),join(j.get('jobGeo')),j.get('url'),j.get('jobDescription') or j.get('jobExcerpt'),j.get('pubDate'),join(j.get('jobType')),True,'remote')
        if not r: continue
        cur = str(j.get('salaryCurrency') or '').upper().strip()
        period = {'annual':'year','yearly':'year','year':'year','hourly':'hour','hour':'hour','monthly':'month','month':'month','weekly':'week','week':'week','daily':'day','day':'day'}.get(str(j.get('salaryPeriod') or '').lower())
        def num(v):
            try:
                n=float(v); return n if 0<n<10000000 else None
            except (ValueError,TypeError): return None
        lo,hi=num(j.get('salaryMin')),num(j.get('salaryMax'))
        if re.fullmatch(r'[A-Z]{3}',cur) and period and (lo is not None or hi is not None) and (lo is None or hi is None or lo<=hi):
            r.update(salary_currency=cur,salary_period=period,salary_min=lo,salary_max=hi)
        rows.append(r)
    return rows

CANADA_RE=re.compile(r"\b(canada|ontario|quebec|québec|british columbia|alberta|manitoba|saskatchewan|nova scotia|new brunswick|newfoundland|labrador|prince edward island|yukon|nunavut|northwest territories|toronto|vancouver|montreal|montréal|ottawa|calgary|edmonton|winnipeg|mississauga|brampton|hamilton|kitchener|waterloo|halifax|regina|saskatoon|quebec city|laval|markham|vaughan|burnaby|richmond hill|oakville|burlington|guelph|kelowna|fredericton|moncton|gatineau|sherbrooke|barrie|oshawa)\b|,\s*(on|qc|bc|ab|mb|sk|ns|nb|nl|pe|pei|yt|nt|nu)\b",re.I)

def matches_canada(r):
    loc=(r.get('location') or '').lower()
    return loc.strip() in ('ca','can') or loc.endswith(', ca') or bool(CANADA_RE.search(loc)) or (r.get('remote') is True and loc.strip() in ('worldwide','anywhere','global','remote worldwide','anywhere in the world'))

def _fetch(client,url,params=None,attempts=4):
    """GET with retries: provider 5xx/429/timeouts are often temporary."""
    last=None
    for i in range(attempts):
        try:
            with client.stream('GET',url,params=params,headers={'Accept':'application/json, application/xml, text/xml, */*'}) as response:
                if response.status_code in (429,500,502,503,504):
                    last=httpx.HTTPStatusError(f'HTTP {response.status_code}',request=response.request,response=response)
                else:
                    response.raise_for_status(); chunks=[]; size=0
                    for chunk in response.iter_bytes():
                        size+=len(chunk)
                        if size>FEED_MAX_BYTES: raise ValueError('Feed exceeds size limit')
                        chunks.append(chunk)
                    return b''.join(chunks)
        except (httpx.TransportError,httpx.TimeoutException) as exc:
            last=exc
        wait=5*(2**i)
        print(f'[fetch] {url} attempt {i+1}/{attempts} failed ({type(last).__name__}: {last}); retrying in {wait}s')
        time.sleep(wait)
    raise last

def refresh(db,provider):
    import json
    url={'yubhub':YUBHUB_URL,'jobicy':JOBICY_URL,'jobbank':settings.JOBBANK_XML_URL}[provider]
    if not safe_url(url): raise ValueError('HTTPS feed URL required')
    trusted=set()   # ids already filtered to Canada by the provider itself
    with httpx.Client(timeout=60,follow_redirects=True) as client:
        if provider=='yubhub':
            rows=None
            for u in [url]+YUBHUB_FALLBACK_URLS:
                try:
                    content=_fetch(client,u)
                    rows=normalize_yubhub(json.loads(content)) if u.endswith('.json') else normalize_xml(content,"yubhub")
                    print(f'[yubhub] loaded from {u}')
                    break
                except (httpx.HTTPError,ValueError,TypeError) as exc:
                    print(f'[yubhub] {u} failed: {type(exc).__name__} {exc}')
            if rows is None: raise ValueError('All YubHub feed URLs failed; keeping previous snapshot')
            if YUBHUB_TRUST_COUNTRY_FEED: trusted.update(r['id'] for r in rows)
        else:
            content=_fetch(client,url,{'geo':'canada'} if provider=='jobicy' else None)
            rows=normalize_xml(content,provider)
        print(f'[{provider}] main feed rows: {len(rows)}')

        if provider=='jobicy':
            # One call per industry (+ one unfiltered) because each call is capped at 100 jobs.
            merged={r['id']:r for r in rows}
            for industry in [None]+JOBICY_INDUSTRIES:
                params={'geo':'canada','count':JOBICY_COUNT}
                if industry: params['industry']=industry
                try:
                    extra=normalize_jobicy_json(json.loads(_fetch(client,JOBICY_JSON_URL,params)))
                except (httpx.HTTPError,ValueError,TypeError) as exc:
                    print(f'[jobicy] industry={industry or "all"} skipped: {type(exc).__name__}')
                    time.sleep(JOBICY_DELAY); continue
                new=0
                for r in extra:
                    trusted.add(r['id'])          # API already filtered with geo=canada
                    if r['id'] not in merged: merged[r['id']]=r; new+=1
                    elif r.get('salary_currency'):
                        merged[r['id']].update({k:r[k] for k in ('salary_currency','salary_period','salary_min','salary_max')})
                print(f'[jobicy] industry={industry or "all"}: {len(extra)} returned, {new} new')
                time.sleep(JOBICY_DELAY)
            rows=list(merged.values())

    if not rows: raise ValueError('Empty or unrecognized feed; keeping previous snapshot')
    before=len({r['id'] for r in rows})
    rows=list({r['id']:r for r in rows if r['id'] in trusted or matches_canada(r)}.values())
    print(f'[{provider}] unique: {before}, kept after Canada check: {len(rows)}')
    if not rows: raise ValueError('No confirmed Canada eligible rows')
    ttl={'yubhub':168,'jobicy':4,'jobbank':24}[provider]
    db.merge(CareerCache(key='canadafeed:v2:'+provider,value=rows,expires_at=datetime.now(timezone.utc)+timedelta(hours=ttl)))
    db.commit(); return len(rows)

# In-memory copy of each provider snapshot. Reading + JSON-decoding the snapshot from the database
# (thousands of jobs, several MB) on every request was the main reason job search was slow.
# The cron refresh script writes to the DB; this copy is re-read every FEED_MEMORY_SECONDS.
FEED_MEMORY_SECONDS=int(os.getenv('FEED_MEMORY_SECONDS','300'))
_MEMORY={}   # provider -> (monotonic time loaded, snapshot expiry, [(row, row expiry datetime|None), ...])

def _load_feed(db,provider):
    hit=db.get(CareerCache,'canadafeed:v2:'+provider)
    if hit is None: raise ValueError('Initial synchronization required')
    expiry=hit.expires_at if hit.expires_at.tzinfo else hit.expires_at.replace(tzinfo=timezone.utc)
    pairs=[(r,parsed_date(r.get('expires_at'))) for r in hit.value]
    _MEMORY[provider]=(time.monotonic(),expiry,pairs)
    return expiry,pairs

def get_feed(db,provider,scope):
    now=datetime.now(timezone.utc)
    cached=_MEMORY.get(provider)
    if cached and time.monotonic()-cached[0]<FEED_MEMORY_SECONDS and cached[1]>now:
        expiry,pairs=cached[1],cached[2]
    else:
        expiry,pairs=_load_feed(db,provider)
    if expiry<=now: raise ValueError('Snapshot expired; refresh required')
    return [r for r,exp in pairs if exp is None or exp>now]

def warm_feeds():
    """Load every enabled snapshot into memory at start-up (called from app/main.py)."""
    from app.database import SessionLocal
    try:
        with SessionLocal() as db:
            for name,enabled in (('yubhub',settings.YUBHUB_ENABLED),('jobicy',settings.JOBICY_ENABLED),('jobbank',bool(settings.JOBBANK_XML_URL))):
                if enabled:
                    try: _load_feed(db,name)
                    except Exception: pass
    except Exception: pass