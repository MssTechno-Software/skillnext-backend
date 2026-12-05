"""Daily CAD exchange rates, fetched by scheduler, never by jobs endpoint."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import httpx
from app.career_providers import CareerCache

URL = 'https://www.bankofcanada.ca/valet/observations/group/FX_RATES_DAILY/json'
KEY = 'canadafx:v1'

def parse_rates(payload):
    rates = {}
    for row in sorted(payload['observations'], key=lambda r: r['d'], reverse=True):
        day = date.fromisoformat(row['d'])
        for key, obj in row.items():
            if not (len(key) == 8 and key.startswith('FX') and key.endswith('CAD')): continue
            code = key[2:5]
            if code in rates: continue
            try: rate = Decimal(obj['v'])
            except (InvalidOperation, KeyError, TypeError, ValueError): continue
            if rate.is_finite() and rate > 0:
                rates[code] = {'rate': str(rate), 'date': day.isoformat()}
    return rates

def refresh_rates(db):
    response = httpx.get(URL, params={'recent': 5}, timeout=30, follow_redirects=True)
    response.raise_for_status()
    rates = parse_rates(response.json())
    if 'USD' not in rates: raise ValueError('No USD/CAD exchange rate returned')
    db.merge(CareerCache(key=KEY, value=rates, expires_at=datetime.now(timezone.utc)+timedelta(days=7)))
    db.commit()
    return rates

def read_rates(db):
    hit = db.get(CareerCache, KEY)
    if not hit: return {}
    return hit.value if isinstance(hit.value, dict) else {}

def cad_salary(row, rates, today=None):
    """Do not mutate shared cached records; hide amounts if currency is unknown."""
    result = dict(row)
    currency = str(row.get('salary_currency') or '').upper().strip()
    result.update(salary_converted=False, salary_exchange_rate=None, salary_exchange_date=None, salary_exchange_source=None)
    factor = Decimal(1)
    today = today or datetime.now(timezone.utc).date()
    if currency != 'CAD':
        try:
            info = rates[currency]
            factor = Decimal(info['rate'])
            age = (today-date.fromisoformat(info['date'])).days
            if not factor.is_finite() or factor <= 0 or not 0 <= age <= 7: raise ValueError('Invalid or stale rate')
        except (KeyError, TypeError, ValueError, InvalidOperation):
            result.update(salary_min=None, salary_max=None, salary_currency=None, salary_period=None)
            return result
    for field in ('salary_min','salary_max'):
        try:
            amount = Decimal(str(row.get(field)))
            result[field] = float((amount*factor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) if amount.is_finite() and amount>0 else None
        except (InvalidOperation, ValueError, TypeError, OverflowError): result[field] = None
    if result['salary_min'] is None and result['salary_max'] is None:
        result.update(salary_currency=None, salary_period=None)
    else:
        result['salary_currency']='CAD'
        if currency != 'CAD':
            result.update(salary_converted=True, salary_exchange_rate=float(factor), salary_exchange_date=info['date'], salary_exchange_source='Bank of Canada')
    return result

if __name__ == '__main__':
    from app.database import engine, SessionLocal
    CareerCache.__table__.create(engine, checkfirst=True)
    with SessionLocal() as db:
        rates = refresh_rates(db)
        print('Exchange rates synchronized:', len(rates), 'USD:', rates['USD'])
