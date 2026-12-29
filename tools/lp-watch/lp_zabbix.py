#!/usr/bin/env python3
"""Zabbix を読むだけの短いコマンド。Claude Code からも人からも使う。*.get と apiinfo.version しか呼ばない。

  lp-zabbix problems                       いま出ている障害
  lp-zabbix hosts                          有効なホストと、つながるかどうか
  lp-zabbix items <ホスト> [検索語]        項目名、最新の値、時刻
  lp-zabbix history <itemid> [時間=24]     1時間ごとの最小・平均・最大(trend)と、直近の値
  lp-zabbix events [日数=7]                障害の履歴
  lp-zabbix get <method> '<JSON>'          そのほかの *.get

設定(600で置く。リポジトリには入れない): ~/.config/lp-watch/zabbix.json  {"url": "http://.../", "token": "..."}
トークンは、読み取りだけの権限にした専用のユーザーで作る。"""
import datetime as dt, json, os, sys, time, urllib.error, urllib.request

CONF = os.environ.get('LPW_CONF', os.path.expanduser('~/.config/lp-watch')) + '/zabbix.json'
SEV = ['未分類', '情報', '警告', '軽度', '重度', '致命的']


def call(method, params):
    if not (method.endswith('.get') or method == 'apiinfo.version'): sys.exit('読み取り(*.get)だけ使えます')
    try:
        with open(CONF) as f: c = json.load(f)
    except (OSError, ValueError): sys.exit(f'{CONF} がないか、読めません')
    h = {'content-type': 'application/json-rpc'}
    if method != 'apiinfo.version': h['authorization'] = 'Bearer ' + c['token']
    q = json.dumps({'jsonrpc': '2.0', 'method': method, 'params': params, 'id': 1}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(c['url'].rstrip('/') + '/api_jsonrpc.php', q, h), timeout=30) as r: d = json.load(r)
    except urllib.error.HTTPError as e: sys.exit(f'Zabbix につながりません: HTTP {e.code}')
    except (OSError, ValueError) as e: sys.exit(f'Zabbix につながりません: {type(getattr(e, "reason", e)).__name__}')
    if 'error' in d: sys.exit(f"Zabbix のエラー: {d['error'].get('data') or d['error'].get('message')}")
    return d['result']


def t(x): return dt.datetime.fromtimestamp(int(x)).strftime('%m/%d %H:%M') if int(x) else 'なし'
def host(h):
    r = call('host.get', {'output': ['hostid'], 'filter': {'host': [h]}}) or call('host.get', {'output': ['hostid'], 'filter': {'name': [h]}})
    return r[0]['hostid'] if r else sys.exit(f'ホスト {h} が見つかりません')


def main(a):
    if not a: sys.exit(__doc__)
    c, a = a[0], a[1:]
    if c == 'problems':
        p = call('problem.get', {'output': ['eventid', 'objectid', 'name', 'severity', 'clock', 'acknowledged'], 'sortfield': 'eventid', 'sortorder': 'DESC', 'limit': 200})
        hs = {x['triggerid']: ','.join(h['name'] for h in x['hosts']) for x in call('trigger.get', {'output': ['triggerid'], 'selectHosts': ['name'], 'triggerids': [x['objectid'] for x in p]})} if p else {}
        for x in sorted(p, key=lambda x: (-int(x['severity']), -int(x['clock']))): print(SEV[int(x['severity'])], t(x['clock']), hs.get(x['objectid'], '?'), x['name'], sep=' | ')
        print(f'{len(p)}件')
    elif c == 'hosts':
        for x in call('host.get', {'output': ['host', 'name'], 'filter': {'status': 0}, 'selectInterfaces': ['ip', 'dns', 'type', 'available', 'error'], 'selectParentTemplates': ['name'], 'sortfield': 'host'}):
            i = ' '.join(f"{ {'1': 'agent', '2': 'SNMP', '3': 'IPMI', '4': 'JMX'}.get(n['type'], n['type'])}={ {'0': '不明', '1': 'つながる', '2': 'つながらない'}.get(n.get('available'), '不明')}" for n in x['interfaces'])
            print(x['host'], x['name'], i or 'IFなし', ', '.join(z['name'] for z in x['parentTemplates']) or 'テンプレートなし', sep=' | ')
    elif c == 'items' and a:
        q = {'output': ['itemid', 'name', 'lastvalue', 'units', 'lastclock', 'state'], 'hostids': host(a[0]), 'monitored': True, 'sortfield': 'name', 'limit': 300}
        if len(a) > 1: q['search'] = {'name': a[1]}
        for x in call('item.get', q): print(x['itemid'], x['name'], x['lastvalue'][:80] + x['units'], t(x['lastclock']), *(['取得できない'] if x['state'] == '1' else []), sep=' | ')
    elif c == 'history' and a:
        n = float(a[1]) if len(a) > 1 else 24; x = call('item.get', {'output': ['name', 'value_type', 'units'], 'itemids': a[0]})
        if not x: sys.exit('その項目はありません')
        x = x[0]; print(x['name'], x['units'])
        if x['value_type'] in '03':
            for r in sorted(call('trend.get', {'output': ['clock', 'value_min', 'value_avg', 'value_max'], 'itemids': a[0], 'time_from': int(time.time() - n * 3600), 'limit': 1000}), key=lambda r: int(r['clock'])): print(t(r['clock']), r['value_min'], r['value_avg'], r['value_max'], sep=' | ')
        print('直近:'); [print(t(r['clock']), r['value'][:200], sep=' | ') for r in call('history.get', {'output': 'extend', 'history': int(x['value_type']), 'itemids': a[0], 'sortfield': 'clock', 'sortorder': 'DESC', 'limit': 10})]
    elif c == 'events':
        e = call('event.get', {'output': ['name', 'severity', 'clock', 'r_eventid'], 'selectHosts': ['name'], 'value': 1, 'source': 0, 'object': 0, 'time_from': int(time.time() - float(a[0] if a else 7) * 86400), 'sortfield': ['clock'], 'sortorder': 'DESC', 'limit': 200})
        for x in e: print(t(x['clock']), SEV[int(x['severity'])], ','.join(h['name'] for h in x['hosts']), x['name'], '復旧済み' if int(x['r_eventid']) else '続いている', sep=' | ')
        print(f'{len(e)}件')
    elif c == 'get' and a: print(json.dumps(call(a[0], json.loads(a[1]) if len(a) > 1 else {}), ensure_ascii=False, indent=1))
    else: sys.exit(__doc__)


if __name__ == '__main__': main(sys.argv[1:])
