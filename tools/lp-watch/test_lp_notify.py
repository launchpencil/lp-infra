#!/usr/bin/env python3
"""lp_notify の試験。本物の通知先や Drive には何も送らない(手元の受け口だけを使う)"""
import http.server, json, os, subprocess, sys, tempfile, threading, time
here = os.path.dirname(os.path.abspath(__file__)); got, tokens, puts, fail = [], [], [], [False]


class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        b = s.rfile.read(int(s.headers['content-length']))
        if s.path == '/token': tokens.append(b); r = b'{"access_token":"t"}'
        else:
            if fail[0]: s.send_response(503); s.end_headers(); return
            got.append(json.loads(b)['content']); r = b'{}'
        s.send_response(200); s.end_headers(); s.wfile.write(r)
    def do_PATCH(s): puts.append((s.path, s.headers['authorization'], s.rfile.read(int(s.headers['content-length'])).decode())); s.send_response(200); s.end_headers()
    def log_message(s, *a): pass


srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f'http://127.0.0.1:{srv.server_port}'; T = tempfile.mkdtemp(); D, C = f'{T}/state', f'{T}/conf'; os.makedirs(D); os.makedirs(f'{C}/webhooks')
os.environ.update(LPW_DIR=D, LPW_CONF=C, LPW_TEST='1', LPW_DRIVE_API=url)
sys.path.insert(0, here)
import lp_notify as N
N.KNOWN = {'site:old': '前から'}
t0 = time.time() - 86400; clock = [t0]; N.time.time = lambda: clock[0]


def state(items, free=(44, 447), last=None):
    json.dump({'items': items, 'last': clock[0] if last is None else last, 'info': {'free': free, 'restarts': []}}, open(f'{D}/state.json', 'w'))
def bad(d): return {'down': True, 'fail': 3, 'ok': 0, 'since': clock[0] - 400, 'detail': d}
good = {'down': False, 'fail': 0, 'ok': 9, 'since': 0, 'detail': 'ok'}
def run(m=3): clock[0] += m * 60; n = len(got); r = lambda *a, **k: (state(*a, **k), N.main('run'), got[n:])[2]; return r
WAN = 'TimeoutError(LAN内からは正常。回線・DNS・ルーター側の可能性)'

assert run()({'db01:MySQL': bad('x')}) == [], '通知先がなければ送らない'
open(f'{C}/webhooks/a', 'w').write(url + '/w'); os.remove(f'{D}/notify.json')
assert run()({'db01:MySQL': good, 'site:old': bad('503')}) == [], '前から止まっているものは知らせない'
m = run()({'db01:MySQL': bad('ConnectionRefusedError')}); assert len(m) == 1 and 'db01:MySQL' in m[0], m
assert run()({'db01:MySQL': bad('ConnectionRefusedError')}) == [], '同じ障害は1回だけ'
assert run()({'db01:MySQL': good}) == [] and run()({'db01:MySQL': bad('x')}) == [], '短い上下では知らせない'
for _ in range(4): assert run()({'db01:MySQL': good}) == []
m = run()({'db01:MySQL': good}); assert len(m) == 1 and '戻りました' in m[0], m
m = run()({'site:a': bad(WAN), 'site:b': bad(WAN)}); assert len(m) == 1 and m[0].count('\n') == 0 and 'a, b' in m[0], m
assert run()({'site:c': bad(WAN)}) == [], '外の障害は1件にまとめる'
m = run()({'site:c': bad(WAN), 'site:d': bad('URLError')}); assert len(m) == 1 and 'site:d' in m[0]
m = run()({}, last=clock[0] - 3600); assert len(m) == 1 and '止まっています' in m[0], m
fail[0] = True; assert run(60)({'node:w1': bad('NotReady')}) == []; assert run()({'node:w1': bad('NotReady')}) == []
fail[0] = False; m = run()({'node:w1': bad('NotReady')}); assert m and 'node:w1' in ''.join(m), ('送れなかった分は後で届く', m)
for _ in range(8): run()({})
m = run()({}, free=(25, 447)); assert '空きが少ない' in m[0]; assert run()({}, free=(31, 447)) == [] and run()({}, free=(29, 447)) == []
open(f'{D}/events.log', 'w').write(time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(clock[0] + 100)) + ' 対策 default/hutility を再起動\n')
m = run()({}, free=(29, 447)); assert '🔧 自動の対策 default/hutility' in m[0], m
key = subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048'], capture_output=True, text=True).stdout
json.dump({'client_email': 'x@y', 'private_key': key, 'token_uri': url + '/token'}, open(f'{T}/k.json', 'w'))
json.dump({'file_id': 'F1', 'key_command': ['cat', f'{T}/k.json']}, open(f'{C}/drive.json', 'w'))
run(20)({'db01:MySQL': good}); assert puts and puts[0][0].startswith('/upload/drive/v3/files/F1?') and 'db01:MySQL' in puts[0][2] and b'assertion=' in tokens[0], puts
import base64, urllib.parse
h, p, s = urllib.parse.parse_qs(tokens[0].decode())['assertion'][0].split('.')
open(f'{T}/pub', 'w').write(subprocess.run(['openssl', 'pkey', '-pubout'], input=key, capture_output=True, text=True).stdout)
open(f'{T}/sig', 'wb').write(base64.urlsafe_b64decode(s + '==')); open(f'{T}/m', 'w').write(f'{h}.{p}')
assert b'OK' in subprocess.run(['openssl', 'dgst', '-sha256', '-verify', f'{T}/pub', '-signature', f'{T}/sig', f'{T}/m'], capture_output=True).stdout
n = len(puts); run(3)({'db01:MySQL': good}); assert len(puts) == n; run(8)({'db01:MySQL': good}); assert len(puts) == n + 1
print('全部通りました\n--- Drive に書く内容の例\n' + puts[-1][2])
