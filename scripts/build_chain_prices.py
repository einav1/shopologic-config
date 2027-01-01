#!/usr/bin/env python3
"""
מחירים לפי רשת לשופולוגית, מקבצי "שקיפות מחירים" שהרשתות מפרסמות לפי חוק.

רץ ב-GitHub Actions (לא בטלפון, ובלי שרת): מוריד בעזרת הספרייה הפתוחה il-supermarket-scraper
את קבצי PriceFull של כמה סניפים בכל רשת, מחשב מחיר אחד לכל מוצר (החציון בין הסניפים),
ושומר קובץ קטן לכל רשת ב-prices/<רשת>.json. האפליקציה מורידה רק את הקובץ של הרשת שנבחרה.

  python build_chain_prices.py --chain HAZI_HINAM   # רשת אחת
  python build_chain_prices.py --index              # בניית prices/index.json מכל הקבצים
רשת שנכשלה לא מוחקת את הקובץ הקודם שלה.
"""
import argparse, datetime, gzip, io, json, re, statistics, sys, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'prices'
DUMPS = ROOT / 'dumps'
STORES = 3          # כמה סניפים לכל רשת
MAX_ITEMS = 25000

# הרשתות שמוצגות באפליקציה (שם הסורק בספרייה → שם בעברית)
CHAINS = {
    'SHUFERSAL': 'שופרסל',
    'RAMI_LEVY': 'רמי לוי',
    'HAZI_HINAM': 'חצי חינם',
    'YOHANANOF': 'יוחננוף',
    'OSHER_AD': 'אושר עד',
    'TIV_TAAM': 'טיב טעם',
    'VICTORY_NEW_SOURCE': 'ויקטורי',
    'YAYNO_BITAN_AND_CARREFOUR': 'יינות ביתן / קרפור',
    'MAHSANI_ASHUK_NEW_SOURCE': 'מחסני השוק',
    'KESHET': 'קשת טעמים',
    'SUPER_YUDA': 'סופר יודה',
    'FRESH_MARKET_AND_SUPER_DOSH': 'פרשמרקט',
    'STOP_MARKET': 'סטופ מרקט',
    'ZOL_VEBEGADOL': 'זול ובגדול',
    'KING_STORE': 'קינג סטור',
    'SHUK_AHIR': 'שוק העיר',
    'SALACH_DABACH': 'סאלח דבאח',
    'SUPER_PHARM': 'סופר-פארם',
    'GOOD_PHARM': 'גוד פארם',
    # BE (של שופרסל): אין לה סורק בספרייה – הסניפים שלה מופיעים בקבצים של שופרסל, ומורידים רק אותם
    'BE_PHARM': 'BE',
}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def unpack(raw: bytes) -> bytes:
    if raw[:2] == b'\x1f\x8b':
        return gzip.decompress(raw)
    if raw[:2] == b'PK':
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            return z.read(z.namelist()[0])
    return raw


def parse_items(xml: bytes):
    """(שם, מחיר, ברקוד) מכל קובץ PriceFull. התגיות שונות קצת בין הרשתות"""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        try:
            root = ET.fromstring(xml.decode('utf-16').encode('utf-8'))
        except Exception:
            return []
    out = []
    for it in root.iter():
        if it.tag.lower() not in ('item', 'product'):
            continue
        f = {c.tag.lower(): (c.text or '').strip() for c in it}
        name = f.get('itemname') or f.get('itemnm') or f.get('manufactureritemdescription') or ''
        price = f.get('itemprice') or f.get('price') or ''
        code = f.get('itemcode') or f.get('barcode') or ''
        try:
            p = float(price)
        except ValueError:
            continue
        if name and 0 < p <= 3000:
            out.append((name, p, code))
    return out


def clean_name(name: str) -> str:
    return re.sub(r'\s+', ' ', name.replace('*', ' ').replace('"', '״')).strip()


SHUFERSAL_PORTAL = 'https://prices.shufersal.co.il'


def _get(url: str) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def _links(html: str) -> list:
    import html as H
    return [H.unescape(u) for u in re.findall(r'href="(https?://[^"]+)"', html)]


def download_be() -> list:
    """BE: קובץ הסניפים של שופרסל → סניפי BE → PriceFull של כמה מהם"""
    base = DUMPS / 'BE_PHARM'
    base.mkdir(parents=True, exist_ok=True)
    page = _get(f'{SHUFERSAL_PORTAL}/FileObject/UpdateCategory?catID=5').decode('utf-8', 'ignore')
    stores_url = next((u for u in _links(page) if 'stores' in u.lower()), None)
    if not stores_url:
        log('BE_PHARM: no stores file'); return []
    xml = unpack(_get(stores_url)).decode('utf-8', 'ignore')
    ids = []
    for blk in re.findall(r'<STORE>(.*?)</STORE>', xml, flags=re.S | re.I):
        f = lambda tag: (re.search(rf'<{tag}>(.*?)</{tag}>', blk, flags=re.S | re.I) or [None, ''])[1].strip()
        sub, name = f('SUBCHAINNAME'), f('STORENAME')
        if re.search(r'\bBE\b|בי פארם|^בי ', f'{sub} {name}', flags=re.I):
            ids.append(f('STOREID'))
    log(f'BE_PHARM: {len(ids)} stores')
    out = []
    for sid in ids[:STORES]:
        try:
            pg = _get(f'{SHUFERSAL_PORTAL}/FileObject/UpdateCategory?catID=2&storeId={sid}').decode('utf-8', 'ignore')
            u = next((x for x in _links(pg) if 'pricefull' in x.lower()), None)
            if not u:
                continue
            dst = base / f'PriceFull_BE_{sid}.gz'
            dst.write_bytes(_get(u)); out.append(dst)
        except Exception as e:
            log(f'  BE store {sid}: {e}')
    return out


def download(chain: str) -> list:
    """מוריד את קבצי PriceFull של הרשת. מחזיר את רשימת הקבצים שירדו"""
    if chain == 'BE_PHARM':
        return download_be()
    from il_supermarket_scarper.scrapper_runner import MainScrapperRunner
    base = DUMPS / chain
    runner = MainScrapperRunner(
        enabled_scrapers=[chain], multiprocessing=1, timeout_in_seconds=600,
        output_configuration={'output_mode': 'disk', 'base_storage_path': str(base)},
        status_configuration={'database_type': 'json', 'base_path': str(DUMPS / f'status_{chain}')},
    )
    runner.run(limit=STORES, files_types=['PRICE_FULL_FILE'], when_date=None)
    return [p for p in base.rglob('*') if p.is_file() and 'price' in p.name.lower()]


CATALOG = json.loads((ROOT / 'scripts/catalog.json').read_text(encoding='utf-8'))['items']


def matches(name: str, item) -> bool:
    if any(x in name for x in item.get('exclude', [])):
        return False
    return all(any(alt in name for alt in group) for group in item['match'])


def catalog_prices(rows) -> dict:
    """מחיר לכל מוצר בקטלוג של האפליקציה (חלב 3%, ביצים L...): החציון של המוצרים המתאימים בטווח הסביר"""
    out = {}
    for item in CATALOG:
        lo, hi = item.get('range', [0, 10**6])
        ps = [p for name, p, _ in rows if lo <= p <= hi and matches(name, item)]
        if ps:
            out[item['id']] = round(statistics.median(ps), 2)
    return out


def build_chain(chain: str):
    files = download(chain)
    log(f'{chain}: {len(files)} files')
    by = {}  # ברקוד (או שם) → {name, prices}
    for path in files:
        try:
            items = parse_items(unpack(path.read_bytes()))
        except Exception as e:
            log(f'  {path.name}: {e}')
            continue
        for name, price, code in items:
            name = clean_name(name)
            if len(name) < 2:
                continue
            key = code if code and len(code) >= 7 and not code.startswith('2') else name
            e = by.setdefault(key, {'name': name, 'code': key if key != name else '', 'prices': []})
            e['prices'].append(price)
    if len(by) < 200:
        log(f'{chain}: only {len(by)} products – keeping the previous file')
        return
    rows = sorted(by.values(), key=lambda e: -len(e['prices']))[:MAX_ITEMS]
    items = sorted(([e['name'], round(statistics.median(e['prices']), 2), e['code']] for e in rows), key=lambda r: r[0])
    OUT.mkdir(exist_ok=True)
    (OUT / f'{chain}.json').write_text(json.dumps({
        'id': chain, 'name': CHAINS.get(chain, chain), 'updated': datetime.date.today().isoformat(),
        'stores': len(files), 'catalog': catalog_prices(items), 'items': items,
    }, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    log(f'{chain}: wrote {len(items)} products')


# אותה רשימה כמו BASKET ב-src/data/basket.ts באפליקציה
BASKET = ['milk3', 'eggsL', 'bread', 'cottage5', 'white5', 'yellow', 'tomato', 'cucumber', 'onion', 'potato', 'banana', 'apple', 'chickbreast', 'rice', 'pasta', 'oil', 'sugar', 'flour', 'coffeeinst', 'toiletpaper', 'dishsoap']


def build_index():
    chains = []
    for chain, name in CHAINS.items():
        f = OUT / f'{chain}.json'
        if not f.exists():
            continue
        d = json.loads(f.read_text(encoding='utf-8'))
        cat = d.get('catalog', {})
        # מחירי סל הבסיס (מדד הסל באפליקציה): כך משווים את כל הרשתות בלי להוריד את הקובץ המלא של כל אחת
        basket = {k: cat[k] for k in BASKET if cat.get(k)}
        chains.append({'id': chain, 'name': name, 'updated': d['updated'], 'count': len(d['items']), 'bytes': f.stat().st_size, 'basket': basket})
    OUT.mkdir(exist_ok=True)
    (OUT / 'index.json').write_text(json.dumps({'updated': datetime.date.today().isoformat(), 'chains': chains}, ensure_ascii=False, indent=1), encoding='utf-8')
    log(f'index: {len(chains)} chains')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--chain')
    ap.add_argument('--index', action='store_true')
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args()
    if a.list:
        print(' '.join(CHAINS))
    elif a.chain:
        build_chain(a.chain)
    elif a.index:
        build_index()
