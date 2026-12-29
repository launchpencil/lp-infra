#!/usr/bin/env python3
"""lp-watch の結果を Discord に知らせ、同じ内容を Google Drive のファイルに書き出す。
サーバーには何もしない。読むのは lp-watch の state.json と events.log だけ。

  run      : 1回分(タイマーから呼ぶ)。通知先や Drive の設定がなければ、その部分は飛ばす
  test     : 通知先に試験の1通を送る
  preview  : 送らずに、いま開いている障害と Drive に書く内容を表示する

設定(どちらも 600 で置く。リポジトリには入れない):
  ~/.config/lp-watch/webhooks/<名前>  Webhook の URL を1行(Discord か Slack)。ファイルを足せば送り先が増える
  ~/.config/lp-watch/drive.json       {"file_id": "...", "key_command": ["kubectl", ...]}
                                      key_command はサービスアカウントの JSON を標準出力に出すコマンド"""
import base64, datetime as dt, json, os, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

HOME = os.environ.get('LPW_HOME', os.path.expanduser('~/lp-watch'))
DIR = os.environ.get('LPW_DIR', os.path.expanduser('~/.local/state/lp-watch'))
CONF = os.environ.get('LPW_CONF', os.path.expanduser('~/.config/lp-watch'))
SAVE = f'{DIR}/notify.json'
HOLD = 10 * 60          # 直ったと知らせるまで、続けて正常な時間。短い上下で何通も出さない
HOLD_LOW = 6 * 3600     # 空き容量はゆっくり動くので長めにする
DRIVE_EVERY = 10 * 60   # Drive の更新間隔。異常が増減したときはすぐ書く
sys.path.insert(0, HOME)
try: import lp_watch as W
except Exception: W = None
KNOWN = getattr(W, 'KNOWN', {}); STALE = getattr(W, 'STALE', 720); WARN = getattr(W, 'WARN_GIB', 30)


def read(p, default=None):
    try:
        with open(p) as f: return json.load(f)
    except (OSError, ValueError): return default


def write(p, d):
    with tempfile.NamedTemporaryFile('w', dir=os.path.dirname(p), delete=False) as f: json.dump(d, f, ensure_ascii=False)
    os.replace(f.name, p)


def hm(t): return dt.datetime.fromtimestamp(t).strftime('%m/%d %H:%M')
def span(s): m = int(s // 60); return f'{m}分' if m < 60 else f'{m // 60}時間{m % 60}分' if m < 1440 else f'{m // 1440}日{m % 1440 // 60}時間'


def active(now):
    """いま異常な項目を、障害の単位にまとめる。外からだけつながらないサイトは1件にする"""
    st = read(f'{DIR}/state.json', {}); last = st.get('last', 0); r = {}
    if now - last > STALE: return {'watch': {'since': last or now, 'text': '見守り(lp-watch)が止まっています'}}, st
    for k, v in st.get('items', {}).items():
        if not v.get('down') or k in KNOWN: continue
        if k.startswith('site:') and 'LAN内からは正常' in str(v.get('detail')):
            g = r.setdefault('wan', {'since': v['since'], 'sites': []}); g['since'] = min(g['since'], v['since']); g['sites'].append(k[5:])
        else: r[k] = {'since': v['since'], 'text': f"{k}: {v.get('detail')}"}
    free = st.get('info', {}).get('free')
    if free and free[0] < WARN and 'nas:SSDの空き' not in r: r['low'] = {'since': last, 'text': f'NASのSSD側の空きが少ない: {free[0]:.0f}GiB'}
    return r, st


def step(sv, now):
    """前回との差から、知らせる文を作って送信待ちに入れる"""
    cur, _ = active(now); op = sv.setdefault('open', {}); lines = []
    if 'watch' in cur:  # 見守りが止まっている間は、ほかの項目は分からない
        for g in op: op[g].pop('clear', None)
        cur = {**{g: op[g] for g in op}, 'watch': cur['watch']}
    for g, v in cur.items():
        if g in op:
            op[g].pop('clear', None)
            if g == 'wan': op[g]['sites'] = sorted(set(op[g].get('sites', [])) | set(v.get('sites', [])))
            continue
        op[g] = dict(v)
        t = f"外から公開サービスにつながらない(家の中では正常。回線・DNS・ルーター側の可能性): {', '.join(v['sites'])}" if g == 'wan' else v['text']
        lines.append(f"{'🟡' if g == 'low' else '🔴'} {t}({hm(v['since'])}から)")
    for g in [g for g in op if g not in cur]:
        c = op[g].setdefault('clear', now)
        if now - c < (HOLD_LOW if g == 'low' else HOLD): continue
        v = op.pop(g); name = '外からの接続' if g == 'wan' else '見守り' if g == 'watch' else 'NASのSSD側の空き' if g == 'low' else g
        lines.append(f"🟢 {name}が戻りました({hm(v['since'])}〜{hm(c)}、{span(c - v['since'])})")
    seen = sv.get('log') or dt.datetime.fromtimestamp(now).isoformat(timespec='seconds')
    for l in tail(400):
        if l[:19] > seen:
            if l[20:].startswith('対策'): lines.append(f'🔧 自動の{l[20:]}')
            seen = l[:19]
    sv['log'] = seen
    if lines:
        for n in dests(): q = sv.setdefault('out', {}).setdefault(n, []); q.append('\n'.join(lines)[:1900]); del q[:-20]
    return bool(lines)


def tail(n):
    try:
        with open(f'{DIR}/events.log') as f: return [l.rstrip('\n') for l in f][-n:]
    except OSError: return []


def dests():
    try: return sorted(f for f in os.listdir(f'{CONF}/webhooks') if not f.startswith('.'))
    except OSError: return []


def post(name, text):
    """1か所へ1通。戻り値は (送れたか, 理由)。URL は表示しない"""
    try:
        with open(f'{CONF}/webhooks/{name}') as f: url = f.read().strip()
    except OSError: return False, '設定を読めない'
    if url.startswith('https://hooks.slack.com/'): body = {'text': text}
    elif url.startswith(('https://discord.com/api/webhooks/', 'https://discordapp.com/api/webhooks/')) or os.environ.get('LPW_TEST') == '1':
        body = {'content': text, 'username': '自宅サーバーの見守り', 'allowed_mentions': {'parse': []}}
    else: return False, 'Discord か Slack の Webhook の URL ではない'
    try: urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), {'content-type': 'application/json', 'user-agent': 'lp-watch (homelab, 1.0)'}), timeout=15).close(); return True, 'ok'
    except urllib.error.HTTPError as e: return False, f'HTTP {e.code}'
    except Exception as e: return False, type(getattr(e, 'reason', e)).__name__


def flush(sv, now):
    names = dests(); out = sv['out'] = {n: q for n, q in sv.get('out', {}).items() if n in names}; res = sv.setdefault('send', {})
    sv['send'] = res = {n: res.get(n, 'まだ送っていない') for n in names}
    for n, q in out.items():
        while q:
            ok, why = post(n, q[0]); res[n] = f'ok({hm(now)})' if ok else f'送れない: {why}({hm(now)})'
            if not ok: break  # 回線が戻るまで残しておき、次の回で送る
            q.pop(0)


def summary(sv, now):
    cur, st = active(now); last = st.get('last', 0); free = st.get('info', {}).get('free'); it = st.get('items', {})
    op = {g: v for g, v in sv.get('open', {}).items() if g in cur}
    L = ['# 自宅サーバーの状態(自動で上書き。手で書いても消えます)', f'書き出した時刻: {dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds")}',
         f'最後の確認: {hm(last) if last else "なし"}', f"判定: {'異常あり' if [g for g in cur if g != 'low'] else '注意あり' if cur else '正常'}",
         'この時刻が20分以上前なら、回線、prox2、lp-maint のどれかが止まっている可能性があります。', '', '## いまの異常']
    L += [f"- {'外からだけつながらない: ' + ', '.join(v['sites']) if g == 'wan' else v['text']} ({hm(op.get(g, v)['since'])}から)" for g, v in cur.items()] or ['- なし']
    L += ['', '## 全項目'] + [f"- {'NG' if v.get('down') else '確認中' if v.get('fail') else 'OK'} {k}: {v.get('detail')}{' (前から停止: ' + KNOWN[k] + ')' if k in KNOWN else ''}" for k, v in sorted(it.items())]
    if free: L += [f'- NASのSSD側の空き: {free[0]:.0f}GiB / {free[1]:.0f}GiB']
    L += [f"- 24時間以内に再起動したPod: {', '.join(st.get('info', {}).get('restarts', [])) or 'なし'}", "- 通知先: " + (', '.join(f'{n} {v}' for n, v in sv.get('send', {}).items()) or '未設定')]
    cut = dt.datetime.fromtimestamp(now - 14 * 86400).isoformat()
    return '\n'.join(L + ['', '## 記録(14日、新しい順、最大300行)'] + ([l for l in tail(3000) if l[:19] >= cut][-300:][::-1] or ['なし'])) + '\n'


def b64(b): return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def drive(text, now):
    """サービスアカウントで、共有済みのファイル1つの中身だけを書き換える。鍵はディスクに置かない"""
    c = read(f'{CONF}/drive.json')
    if not c: return '未設定'
    try:
        k = json.loads(subprocess.run(c['key_command'], capture_output=True, timeout=20, check=True).stdout)
        api = os.environ.get('LPW_DRIVE_API', 'https://www.googleapis.com'); aud = k['token_uri'] if os.environ.get('LPW_TEST') == '1' else 'https://oauth2.googleapis.com/token'
        head = b64(b'{"alg":"RS256","typ":"JWT"}') + '.' + b64(json.dumps({'iss': k['client_email'], 'scope': 'https://www.googleapis.com/auth/drive', 'aud': 'https://oauth2.googleapis.com/token', 'iat': int(now), 'exp': int(now) + 600}).encode())
        with tempfile.NamedTemporaryFile() as f:
            f.write(head.encode()); f.flush()
            sig = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', '/dev/stdin', f.name], input=k['private_key'].encode(), capture_output=True, timeout=10, check=True).stdout
        q = urllib.parse.urlencode({'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': f'{head}.{b64(sig)}'}).encode()
        with urllib.request.urlopen(aud, q, timeout=15) as r: tok = json.load(r)['access_token']
        u = f"{api}/upload/drive/v3/files/{urllib.parse.quote(c['file_id'], safe='')}?uploadType=media&supportsAllDrives=true"
        urllib.request.urlopen(urllib.request.Request(u, text.encode(), {'authorization': f'Bearer {tok}', 'content-type': 'text/plain; charset=utf-8'}, method='PATCH'), timeout=20).close()
        return 'ok'
    except urllib.error.HTTPError as e: return f'HTTP {e.code}'
    except subprocess.SubprocessError: return '鍵の読み取りか署名に失敗'
    except Exception as e: return type(getattr(e, 'reason', e)).__name__


def main(cmd):
    now = time.time(); os.makedirs(DIR, exist_ok=True); sv = read(SAVE, {})
    if cmd == 'test':
        r = {n: post(n, f'✅ 通知の試験です({hm(now)})。このあとは、異常と復旧のときだけ届きます。') for n in dests()}
        for n, (ok, why) in r.items(): print(n, '送れました' if ok else f'送れませんでした: {why}')
        if not r: print('通知先が未設定です')
        return 0 if r and all(ok for ok, _ in r.values()) else 1
    if cmd == 'preview': print(summary(sv, now)); return 0
    changed = step(sv, now); flush(sv, now)
    if changed or sv.get('drive') not in ('ok', '未設定') or now - sv.get('drive_at', 0) >= DRIVE_EVERY - 30:
        sv['drive'] = drive(summary(sv, now), now); sv['drive_at'] = now
        if sv['drive'] not in ('ok', '未設定'): print('Drive:', sv['drive'])
    write(SAVE, sv)
    return 0


if __name__ == '__main__':
    if sys.argv[1:] not in (['run'], ['test'], ['preview']): sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
