"""Run from project root. Cron handles timing; no web server scheduler needed."""
import argparse
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import tempfile
from html import unescape
import httpx
from app.config import settings
from app.canada_wages import SOURCE, parse_csv
from app.database import engine, SessionLocal
from app.career_providers import CareerCache
from app.job_feeds import refresh


def wages():
    with httpx.Client(timeout=90, follow_redirects=True) as c:
        page=c.get(SOURCE) if not settings.CANADA_WAGE_URL else None
        if page is not None: page.raise_for_status()
        links=re.findall(r'https://open\.canada\.ca/data/dataset/[^\s"<>]+/download/[^\s"<>]+\.csv',unescape(page.text if page is not None else ""),re.I)
        candidates=[(int(m.group(1)),u) for u in links if (m:=re.search(r'wage(20\d{2})opendata',u,re.I))]
        if settings.CANADA_WAGE_URL:
            candidates=[(settings.CANADA_WAGE_YEAR,settings.CANADA_WAGE_URL)]
        if not candidates: raise ValueError('Cannot discover wage CSV; inspect official catalogue')
        year,url=max(candidates)
        path=Path(settings.CANADA_WAGE_FILE); path.parent.mkdir(parents=True,exist_ok=True)
        marker=path.with_suffix('.year')
        if path.exists() and marker.exists() and marker.read_text().strip()==str(year):
            print('Wages already current:',year); return
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            try:
                with c.stream('GET',url) as r:
                    r.raise_for_status(); size=0
                    for chunk in r.iter_bytes():
                        size+=len(chunk)
                        if size>100_000_000: raise ValueError('CSV too large')
                        f.write(chunk)
            except Exception:
                tmp.unlink(missing_ok=True); raise
        try:
            count=len(parse_csv(tmp))
            if count<100: raise ValueError('Unexpectedly small national wage snapshot')
            os.replace(tmp,path); marker.write_text(str(year)); print('Wages:',year,count)
        finally: tmp.unlink(missing_ok=True)


# def main():
#     parser=argparse.ArgumentParser(); parser.add_argument('provider',choices=['wages','yubhub','jobicy','jobbank']); args=parser.parse_args()
#     if args.provider=='wages': wages(); return
#     enabled={'yubhub':settings.YUBHUB_ENABLED,'jobicy':settings.JOBICY_ENABLED,'jobbank':bool(settings.JOBBANK_XML_URL)}
#     if not enabled[args.provider]: print('Provider disabled'); return
#     CareerCache.__table__.create(engine,checkfirst=True)
#     with SessionLocal() as db: print(args.provider,refresh(db,args.provider))

# if __name__=='__main__': main()

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('provider',choices=['wages','yubhub','jobicy','jobbank']); args=parser.parse_args()
    if args.provider=='wages': wages(); return
    enabled={'yubhub':settings.YUBHUB_ENABLED,'jobicy':settings.JOBICY_ENABLED,'jobbank':bool(settings.JOBBANK_XML_URL)}
    if not enabled[args.provider]: print('Provider disabled'); return
    CareerCache.__table__.create(engine,checkfirst=True)
    with SessionLocal() as db:
        try:
            print(args.provider, refresh(db,args.provider))
        except Exception as exc:
            print(f'Refresh failed ({type(exc).__name__}): {exc}')
            hit=db.get(CareerCache,'canadafeed:v2:'+args.provider)
            if hit:
                hit.expires_at=datetime.now(timezone.utc)+timedelta(hours=12)
                db.commit()
                print('Kept previous snapshot for 12 more hours.')
