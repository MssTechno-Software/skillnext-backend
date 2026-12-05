import os
os.environ.setdefault('DATABASE_URL','sqlite:///:memory:')
os.environ.setdefault('JWT_SECRET','offline-test-only')
from app.job_salary import verify_salary, market_salary, TRULIOO_URL
from app.job_currency import cad_salary
from app.job_feeds import normalize_jobicy_json
from app.config import settings

def test_verified_cad():
    r=dict(apply_url=TRULIOO_URL,salary_currency='USD',salary_min=102090,salary_max=123000,salary_period='year')
    assert cad_salary(verify_salary(r),{})['salary_min']==102090
    assert cad_salary(verify_salary(r),{})['salary_currency']=='CAD'
    assert cad_salary(verify_salary(dict(r,apply_url='https://example.com/job')),{})['salary_min'] is None

def test_json():
    j=dict(jobTitle='Python Developer',companyName='Example',jobGeo='Canada',url='https://example.com/job',salaryMin=80000,salaryMax=100000,salaryCurrency='CAD',salaryPeriod='year')
    assert normalize_jobicy_json({'jobs':[j]})[0]['salary_min']==80000
    assert normalize_jobicy_json({'jobs':[dict(j,salaryCurrency=None)]})[0]['salary_min'] is None

def test_benchmark(tmp_path,monkeypatch):
    p=tmp_path/'wages.csv'; p.write_text('NOC,Geography,Low Wage,Median Wage,High Wage,NOC Title\n21232,CAN,30,45,65,Software developers\n')
    p.with_suffix('.year').write_text('2026')
    monkeypatch.setattr(settings,'CANADA_WAGE_FILE',str(p))
    assert market_salary(None,{'title':'Python Developer'})['medianCad']==45
    assert market_salary(None,{'title':'Accountant'}) is None
