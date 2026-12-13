#!/usr/bin/env python3
"""
מבצעים לפי רשת לשופולוגית, מקבצי PromoFull ש"שקיפות המחירים" מחייבת את הרשתות לפרסם.

רץ ב-GitHub Actions פעמיים ביום (בלי שרת): מוריד את קבצי המבצעים של כמה סניפים בכל רשת,
מחבר כל מבצע לשמות המוצרים (לפי הברקוד, מתוך prices/<רשת>.json), ושומר prices/promos/<רשת>.json.
האפליקציה מורידה רק את הרשתות שהיא צריכה, ומסננת בעצמה לפי התאריכים (מבצע שנגמר לא מוצג).

  python build_chain_promos.py --chain SHUFERSAL
  python build_chain_promos.py --parse file.xml      # בדיקה מקומית של קובץ אחד
מבצעים שלא נכנסים: עם קופון, עם מתנה, עם מינימום קנייה, לבעלי כרטיס אשראי מסוים.
"""
import argparse, datetime, json, re, statistics, sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_chain_prices import CHAINS, DUMPS, OUT, STORES, CATALOG, matches, unpack, clean_name, log  # noqa: E402

PROMO_OUT = OUT / 'promos'
MAX_NAMES = 120      # מבצע על הרבה מאוד מוצרים (כל המחלקה) – שומרים חלק מהשמות
MAX_PROMOS = 6000


def num(s, default=0.0):
    try:
        return float(str(s).replace(',', '.').strip())
    except (TypeError, ValueError):
        return default


def day(s: str) -> str:
    """'2026-12-31', '2026-12-31T23:59:00', '31/12/2026' → '2026-12-31' (ריק אם לא מובן)"""
    s = (s or '').strip()
    m = re.match(r'(\d{4})-(\d{1,2})-(\d{1,2})', s)
    if m:
        return f'{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}'
    m = re.match(r'(\d{1,2})[/.](\d{1,2})[/.](\d{4})', s)
    if m:
        return f'{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}'
    return ''


def _flat(el):
    """כל הערכים מתחת לאלמנט: שם תגית (באותיות קטנות) → רשימת ערכים"""
    out = {}
    for c in el.iter():
        if c is el:
            continue
        t = (c.text or '').strip()
        if t:
            out.setdefault(c.tag.lower(), []).append(t)
    return out


def _codes(el):
    """הברקודים במבצע, בלי מוצרים שהם המתנה"""
    codes = []
    for it in el.iter():
        if it.tag.lower() not in ('item', 'promotionitem'):
            continue
        f = {c.tag.lower(): (c.text or '').strip() for c in it}
        if f.get('isgiftitem') == '1':
            continue
        if f.get('itemcode'):
            codes.append(f['itemcode'])
    if not codes:
        codes = [c.text.strip() for c in el.iter() if c.tag.lower() == 'itemcode' and c.text and c.text.strip()]
    return codes


def parse_promos(xml: bytes):
    """רשימת מבצעים מקובץ PromoFull. עובד גם עם <Promotion> וגם עם <Sale> (שורה לכל מוצר)"""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        try:
            root = ET.fromstring(xml.decode('utf-16').encode('utf-8'))
        except Exception:
            return []
    promos = {}
    for el in root.iter():
        tag = el.tag.lower()
        if tag not in ('promotion', 'sale'):
            continue
        f = _flat(el)
        g = lambda k, d='': (f.get(k) or [d])[0]
        pid = g('promotionid') or g('promotiondescription')
        if not pid:
            continue
        # "0 - כלל הלקוחות" / "1 - המועדון" → '0' / '1'
        clubs = {(re.match(r'\s*(\d+)', c) or [None, c.strip()])[1] for c in f.get('clubid', [])}
        if tag == 'sale' and pid in promos:      # שורה נוספת של אותו מבצע – רק הברקוד
            promos[pid]['codes'] += _codes(el)
            continue
        promos[pid] = {
            'id': pid,
            'desc': clean_name(g('promotiondescription')),
            'start': day(g('promotionstartdate')),
            'end': day(g('promotionenddate')),
            'min': max(1.0, num(g('minqty', '1'), 1.0)),
            'price': num(g('discountedprice')),
            'rate': num(g('discountrate')),
            'minbuy': num(g('minpurchaseamnt') or g('minpurchaseamount')),
            'coupon': g('additionaliscoupon') == '1',
            'gift': num(g('additionalgiftcount')) > 0,
            'clubs': clubs,
            'codes': _codes(el),
        }
    return list(promos.values())


def usable(p) -> bool:
    if p['coupon'] or p['gift'] or p['minbuy'] > 0 or not p['codes']:
        return False
    if p['clubs'] and not (p['clubs'] & {'0', '1'}):   # רק לבעלי כרטיס מסוים / קבוצה אחרת
        return False
    return p['price'] > 0 or p['rate'] > 0


def reward(p, regular: float):
    """(כמות, מחיר לכמות, אחוז הנחה). DiscountedPrice הוא בדרך כלל המחיר לכל הכמות ("2 ב-10"),
    ויש רשתות שרושמות מחיר ליחידה – בוחרים את הפירוש שנותן מחיר ליחידה סביר מול המחיר הרגיל"""
    q = int(p['min']) if p['min'] == int(p['min']) else p['min']
    if p['price'] > 0:
        total = p['price']
        if regular > 0:
            per_total, per_unit = total / q, total
            ok = lambda u: 0.45 * regular <= u <= 0.99 * regular
            if not ok(per_total) and ok(per_unit) and q > 1:
                total = round(per_unit * q, 2)
            elif not ok(per_total):
                return None
        return q, round(total, 2), 0
    rate = p['rate'] / 100 if p['rate'] > 100 else p['rate']
    if 0 < rate < 90:
        return q, 0, round(rate, 1)
    return None


def build_promos(chain: str, files=None):
    prices = OUT / f'{chain}.json'
    if not prices.exists():
        log(f'{chain}: no price file – skipping promos')
        return
    pf = json.loads(prices.read_text(encoding='utf-8'))
    by_code = {r[2]: (r[0], r[1]) for r in pf['items'] if len(r) > 2 and r[2]}
    if files is None:
        files = download_promos(chain)
    log(f'{chain}: {len(files)} promo files')
    today = datetime.date.today().isoformat()
    merged = {}
    n_stores = 0
    st = {'parsed': 0, 'unusable': 0, 'ended': 0, 'nocode': 0, 'noreward': 0}
    sample = None
    for path in files:
        try:
            ps = parse_promos(unpack(path.read_bytes()))
        except Exception as e:
            log(f'  {path.name}: {e}')
            continue
        if ps:
            n_stores += 1
        st['parsed'] += len(ps)
        if ps and sample is None and any(not q['coupon'] for q in ps):
            q0 = next(q for q in ps if not q['coupon']); sample = {**q0, 'clubs': sorted(q0['clubs']), 'codes': q0['codes'][:3]}
        for p in ps:
            if not usable(p):
                st['unusable'] += 1
                continue
            if p['end'] and p['end'] < today:
                st['ended'] += 1
                continue
            key = p['id']
            m = merged.get(key)
            if m:
                m['stores'] += 1
                m['codes'] = list(dict.fromkeys(m['codes'] + p['codes']))
            else:
                merged[key] = {**p, 'stores': 1}
    if n_stores == 0:
        log(f'{chain}: no promo files parsed – keeping the previous file')
        return
    out, catalog = [], {}
    for p in merged.values():
        known = [by_code[c] for c in p['codes'] if c in by_code]
        if not known:
            st['nocode'] += 1
            continue
        regular = statistics.median([pr for _, pr in known])
        r = reward(p, regular)
        if not r:
            st['noreward'] += 1
            continue
        q, total, pct = r
        names = sorted({n for n, _ in known})
        idx = len(out)
        club = 0 if (not p['clubs'] or '0' in p['clubs']) else 1
        out.append([p['desc'][:80], q, total, pct, p['start'], p['end'], club, p['stores'], names[:MAX_NAMES]])
        for item in CATALOG:
            lo, hi = item.get('range', [0, 10**6])
            if any(lo <= pr <= hi and matches(n, item) for n, pr in known):
                catalog.setdefault(item['id'], []).append(idx)
        if len(out) >= MAX_PROMOS:
            break
    log(f'{chain}: stats {st}')
    if sample:
        log(f'{chain}: sample {json.dumps(sample, ensure_ascii=False)[:600]}')
    if not out and st['parsed'] == 0:
        try:
            raw = unpack(files[0].read_bytes())
            log(f'{chain}: head {raw[:700]!r}')
        except Exception:
            pass
    PROMO_OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    (PROMO_OUT / f'{chain}.json').write_text(json.dumps({
        'id': chain, 'name': CHAINS.get(chain, chain), 'updated': now, 'stores': n_stores,
        # [תיאור, כמות, מחיר לכמות (0 = הנחה באחוזים), אחוז, התחלה, סיום, 1=לחברי מועדון, בכמה סניפים, שמות המוצרים]
        'promos': out, 'catalog': catalog,
    }, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    log(f'{chain}: wrote {len(out)} promos ({len(catalog)} catalog products)')


def download_promos(chain: str) -> list:
    from il_supermarket_scarper.scrapper_runner import MainScrapperRunner
    base = DUMPS / f'promo_{chain}'
    runner = MainScrapperRunner(
        enabled_scrapers=[chain], multiprocessing=1, timeout_in_seconds=600,
        output_configuration={'output_mode': 'disk', 'base_storage_path': str(base)},
        status_configuration={'database_type': 'json', 'base_path': str(DUMPS / f'status_promo_{chain}')},
    )
    runner.run(limit=STORES, files_types=['PROMO_FULL_FILE'], when_date=None)
    return [p for p in base.rglob('*') if p.is_file() and 'promo' in p.name.lower()]


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--chain')
    ap.add_argument('--parse')
    ap.add_argument('--files', nargs='*')
    a = ap.parse_args()
    if a.parse:
        for p in parse_promos(unpack(Path(a.parse).read_bytes())):
            print(json.dumps({**p, 'clubs': sorted(p['clubs']), 'usable': usable(p)}, ensure_ascii=False))
    elif a.chain:
        build_promos(a.chain, [Path(f) for f in a.files] if a.files is not None else None)
