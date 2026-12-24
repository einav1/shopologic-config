#!/usr/bin/env python3
"""
הורדת מחירים מישראל, בענן (Google Cloud Run, תל אביב) – לרשתות שחוסמות גישה מחו"ל.

רץ פעם בלילה: מביא את הגרסה האחרונה של המאגר, מוריד כל רשת בנפרד עם scripts/build_chain_prices.py,
שומר ב-prices/, וכותב STATUS.md – עמוד מצב קריא. רשת שנכשלה לא מוחקת את המחירים הקודמים שלה.

משתני סביבה:
  DRY_RUN=1      ניסיון: מוריד ומשווה למחירים הקיימים, בלי לשמור כלום ובלי צורך במפתח
  GITHUB_TOKEN   מפתח עם הרשאת כתיבה למאגר הזה בלבד (מ-Secret Manager)
  CHAINS         רשתות, מופרדות ברווח (ברירת מחדל: חמש הרשתות שחסומות מחו"ל)
קוד היציאה 1 אם רשת אחת לפחות נכשלה, כדי שהריצה תסומן ככישלון.
"""
import base64, datetime, json, os, shutil, statistics, subprocess, sys, tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = os.environ.get('REPO_URL', 'https://github.com/einav1/shopologic-config.git')
DEFAULT = 'HAZI_HINAM SUPER_PHARM VICTORY_NEW_SOURCE YAYNO_BITAN_AND_CARREFOUR MAHSANI_ASHUK_NEW_SOURCE'
TIMEOUT = int(os.environ.get('CHAIN_TIMEOUT', '600'))
STALE_DAYS = 2


def log(*a):
    print(*a, flush=True)


def read(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def compare(old, new) -> str:
    """כמה מוצרים, וכמה מהמחירים זהים לקודמים – כדי לראות שהקובץ הגיוני"""
    if not old:
        return f"{len(new['items'])} מוצרים"
    a = {i[2]: i[1] for i in old['items'] if i[2]}
    both = [(a[i[2]], i[1]) for i in new['items'] if i[2] in a]
    if not both:
        return f"{len(new['items'])} מוצרים"
    same = round(100 * sum(abs(x - y) < 0.01 for x, y in both) / len(both))
    return f"{len(new['items'])} מוצרים (היו {len(old['items'])}), {same}% מהמחירים בלי שינוי"


def suspicious(old, new) -> str:
    """קובץ שנראה שבור לא נשמר: חצי מהמוצרים נעלמו, או שהמחירים קפצו"""
    if not old:
        return ''
    if len(new['items']) < len(old['items']) * 0.5:
        return f"רק {len(new['items'])} מוצרים במקום {len(old['items'])}"
    a = {i[2]: i[1] for i in old['items'] if i[2]}
    r = [i[1] / a[i[2]] for i in new['items'] if a.get(i[2])]
    if len(r) >= 100 and not 0.7 < statistics.median(r) < 1.4:
        return f'המחירים השתנו פי {statistics.median(r):.1f}'
    return ''


def fetch(repo: Path, chain: str):
    """(הצליח, הערה). המפתח לא עובר לתהליך שמוריד מהאתרים"""
    f = repo / 'prices' / f'{chain}.json'
    before = f.read_bytes() if f.exists() else None
    old = read(f)
    f.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != 'GITHUB_TOKEN'}
    note = ''
    try:
        p = subprocess.run([sys.executable, 'scripts/build_chain_prices.py', '--chain', chain], cwd=repo, env=env,
                           timeout=TIMEOUT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        tail = '\n'.join(p.stdout.strip().splitlines()[-15:])
        if p.returncode:
            note = 'ההורדה נכשלה'
    except subprocess.TimeoutExpired:
        tail, note = '', f'עברו {TIMEOUT // 60} דקות בלי תשובה'
    finally:
        shutil.rmtree(repo / 'dumps', ignore_errors=True)
    new = read(f)
    if new and not note:
        note = suspicious(old, new)
        if not note:
            return True, compare(old, new)
    if before is None:
        f.unlink(missing_ok=True)
    else:
        f.write_bytes(before)
    log(f'--- {chain}: סוף הפלט ---\n{tail}')
    return False, note or 'האתר לא החזיר קבצים (אולי חסום)'


def status_page(repo: Path, results: dict, now: datetime.datetime) -> str:
    idx = read(repo / 'prices' / 'index.json') or {'chains': []}
    rows, bad = [], 0
    for c in idx['chains']:
        try:
            age = (now.date() - datetime.date.fromisoformat(c['updated'][:10])).days
        except ValueError:
            age = 999
        ok = age < STALE_DAYS and results.get(c['id'], (True, ''))[0]
        bad += not ok
        note = results.get(c['id'], (True, ''))[1]
        rows.append((ok, f"| {'✅' if ok else '❌'} | {c['name']} | {c['updated']} | {c['count']:,} | {note} |"))
    head = '✅ **הכול תקין**' if not bad else f'❌ **{bad} רשתות דורשות בדיקה**' if bad > 1 else '❌ **רשת אחת דורשת בדיקה**'
    body = '\n'.join(r for _, r in sorted(rows, key=lambda x: x[0]))
    return (f"# מצב עדכון המחירים\n\n{head}\n\nהריצה האחרונה בענן: **{now:%d.%m.%Y %H:%M}** (שעון ישראל)\n\n"
            f"אם התאריך הזה ישן מיומיים, המשימה בענן לא רצה.\n\n"
            f"| | רשת | עודכן | מוצרים | הערה |\n|---|---|---|---|---|\n{body}\n")


def git(repo: Path, *args, auth=False):
    env = dict(os.environ)
    token = env.pop('GITHUB_TOKEN', '')
    if auth and token:
        basic = base64.b64encode(f'x-access-token:{token.strip()}'.encode()).decode()
        env.update(GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='http.https://github.com/.extraheader', GIT_CONFIG_VALUE_0=f'AUTHORIZATION: basic {basic}')
    return subprocess.run(['git', *args], cwd=repo, env=env, capture_output=True, text=True)


def push(repo: Path, now) -> bool:
    git(repo, 'config', 'user.name', 'prices-bot')
    git(repo, 'config', 'user.email', 'prices-bot@users.noreply.github.com')
    git(repo, 'add', 'prices', 'STATUS.md')
    git(repo, 'commit', '-qm', f'Chain prices from Israel (cloud) {now:%Y-%m-%d}')
    err = ''
    for _ in range(3):
        r = git(repo, 'push', '-q', 'origin', 'HEAD:main', auth=True)
        if r.returncode == 0:
            return True
        err = r.stderr
        # מישהו עדכן בינתיים: מצרפים, ובהתנגשות (index / STATUS) הקבצים שלנו קובעים
        git(repo, 'fetch', '-q', 'origin', 'main')
        if git(repo, 'rebase', '-q', '-X', 'theirs', 'origin/main').returncode:
            git(repo, 'rebase', '--abort')
    log('השמירה ב-GitHub נכשלה:', err.strip()[-300:])
    return False


def main() -> int:
    dry = os.environ.get('DRY_RUN') == '1'
    if not dry and not os.environ.get('GITHUB_TOKEN'):
        log('חסר GITHUB_TOKEN. לניסיון בלי שמירה: DRY_RUN=1')
        return 2
    now = datetime.datetime.now(ZoneInfo('Asia/Jerusalem'))
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / 'repo'
        c = subprocess.run(['git', 'clone', '-q', '--depth', '20', REPO, str(repo)], capture_output=True, text=True)
        if c.returncode:
            log('לא הצלחנו להביא את המאגר:', c.stderr.strip()[-300:])
            return 2
        results = {}
        for chain in os.environ.get('CHAINS', DEFAULT).split():
            results[chain] = fetch(repo, chain)
            log(('✅' if results[chain][0] else '❌'), chain, '–', results[chain][1])
        subprocess.run([sys.executable, 'scripts/build_chain_prices.py', '--index'], cwd=repo, check=True)
        page = status_page(repo, results, now)
        (repo / 'STATUS.md').write_text(page, encoding='utf-8')
        failed = [k for k, v in results.items() if not v[0]]
        log(f'\nסיכום: {len(results) - len(failed)} מתוך {len(results)} רשתות ירדו')
        if dry:
            log('ניסיון בלבד – לא נשמר כלום.')
        elif not push(repo, now):
            return 1
        return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
