#!/usr/bin/env python3
"""שירות ההבנה של העוזר החכם: מקבל טקסט שאלה, מחזיר JSON עם סוג השאלה.
לא מקבל ולא שומר שום נתון אחר. אין לוג של תוכן השאלות. הגבלה: QUOTA שאלות ביום לכל מכשיר."""
import json, os, time, hashlib, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LLAMA = 'http://127.0.0.1:8081/v1/chat/completions'
QUOTA = int(os.environ.get('ASK_QUOTA', '20'))
SYS = 'סווג את השאלה לעוזר של שופולוגית. החזר JSON בלבד.'
FAQ_IDS = json.load(open('/opt/shopologic/faq_ids.json'))
CATS = ['super','cafe','ready','food','clothes','fuel','subs','health','beauty','gifts','toys','edu']
N = lambda t: {'anyOf': [t, {'type': 'null'}]}
# סדר השדות כמו בקובץ הלימוד (א-ב), כדי שהמודל יכתוב באותו סדר שלמד
SCHEMA = {'type':'object','properties':{
  'amount':N({'type':'number'}),'category':N({'type':'string','enum':CATS}),'faq_id':N({'type':'string','enum':FAQ_IDS}),
  'intent':{'type':'string','enum':['spent','count','remaining','top','precheck','compare','improve','faq','other']},
  'merchant':N({'type':'string','maxLength':40}),'online':N({'type':'boolean'}),'per':N({'type':'string','enum':['day']}),
  'period':N({'type':'string','enum':['today','week','prev']})},
  'required':['amount','category','faq_id','intent','merchant','online','per','period']}
used, lock = {}, threading.Lock()
day = lambda: time.strftime('%Y-%m-%d')


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass  # בלי לוג של בקשות
    def send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        self.send(200, {'ok': True}) if self.path == '/health' else self.send(404, {})
    def do_POST(self):
        if self.path != '/ask': return self.send(404, {})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 2000)))
            q = str(body.get('q', '')).strip()[:300]; dev = hashlib.sha256(str(body.get('device', '')).encode()).hexdigest()[:16]
        except Exception: return self.send(400, {'error': 'bad request'})
        if not q or not dev: return self.send(400, {'error': 'bad request'})
        with lock:
            k = (dev, day()); n = used.get(k, 0)
            if n >= QUOTA: return self.send(429, {'error': 'quota'})
            used[k] = n + 1
            if len(used) > 200000: used.clear()
        req = json.dumps({'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': q}], 'max_tokens': 100, 'temperature': 0,
                          'response_format': {'type': 'json_schema', 'json_schema': {'name': 'ask', 'schema': SCHEMA}}}).encode()
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request(LLAMA, req, {'Content-Type': 'application/json'}), timeout=12).read())
            self.send(200, json.loads(r['choices'][0]['message']['content']))
        except Exception: self.send(503, {'error': 'busy'})

ThreadingHTTPServer(('127.0.0.1', 8080), H).serve_forever()
