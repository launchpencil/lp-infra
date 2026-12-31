#!/usr/bin/env python3
"""NEC UNIVERGE IX の show running-config を、秘密の値を伏せて保存する。

  ixmask.py <名前>          画面に設定を貼り付け、空の行で Ctrl+D。伏せた版だけを保存する
  ixmask.py --check <名前>  パスワードなどを打ち込み、伏せた版に残っていないか確かめる

- 貼り付けた元の文字は画面にもファイルにも残さない。書き込むのは伏せたあとの行だけ
- 秘密の値が来る場所を伏せ、さらに、下の SAFE にない命令は値を全部伏せる(知らない命令は安全側に倒す)
"""
import getpass, os, re, sys, tempfile, termios

OUT = os.path.expanduser('~/router-config')
X = '****'
# これらの語のあとは、行の終わりまで伏せる
SECRET = {'password', 'secret-password', 'secret', 'key', 'community', 'psk', 'pre-shared-key',
          'passphrase', 'token', 'hash', 'myname', 'username', 'user', 'keyid', 'account',
          'query', 'url', 'license', 'license-key', 'credential', 'string', 'hostid'}
# 語の一部に含む形も同じ扱い(authentication-key、message-digest-key など)
SECRETISH = re.compile(r'passw|passphrase|secret|credential|community|token|-key$')
ALGO = re.compile(r'^(sha\S*|md5)$')                      # ike proposal の hash sha2-256 などは残す
# 値を残してよい命令。ここにないものは、命令の名前だけ残す
SAFE = set('''access-list action address-family arp assignable-range auto-connect auto-negotiation bandwidth
bridge bridge-group class class-map clock default-gateway description device dialer dns dns-server duplex
domain-name encapsulation end event exit hostname ia-pd idle-time igmp ike ikev2 information-refresh interface
ip ipsec ipv6 ipv6-prefix lease-time lldp logging mac-address match mdix media-type mss mtu multicast neighbor network
network-monitor no ntp option-request originate-default passive-interface policy-map port port-protected ppp
priority proxy-dns qos queue-limit rapid-commit redistribute route-map router service service-policy set sflow shutdown
snmp-agent speed ssh-server subnet-mask syslog system telnet-server terminal terminal-length timeout timers timezone track
tunnel ufs vlan-group vrrp watch-group aggregate-address http-server web-console accept-only fixed-assignment
filter authentication lcp ipcp ipv6cp maximum-paths nat napt mode'''.split())
SNMP = {'snmp-agent', 'ip', 'ipv6', 'enable', 'host', 'trap', 'traps', 'version', '1', '2', '2c', '3', 'source',
        'interface', 'access-list', 'ro', 'read-only', 'link', 'cold', 'warm'}
IPV4 = re.compile(r'^\d{1,3}(\.\d{1,3}){3}(/\d+)?$')
IPV6 = re.compile(r'^(?=.*:.*:)[0-9a-fA-F:.]+(%\S+)?(/\d+)?$')
IFNAME = re.compile(r'^(Fast|Gigabit)?Ethernet|^(Tunnel|BVI|Loopback|Null|USB)[-A-Za-z]*\d', re.I)


def words(w, head):
    """1行の単語を伏せる。w は単語の並び"""
    out, i = [], 0
    while i < len(w):
        t, low = w[i], w[i].lower()
        nxt = w[i + 1] if i + 1 < len(w) else ''
        out.append(t if not leaky(t) else X)
        hot = low in SECRET or SECRETISH.search(low) or (low == 'authentication' and i > 0)
        if low == 'service' or w[0] == 'service':          # service password-encryption は命令の名前
            hot = False
        if hot and nxt and not (low == 'hash' and ALGO.match(nxt)):
            return out + [X]
        i += 1
    if head == 'snmp-agent':
        out = [t if t.lower() in SNMP or IPV4.match(t) or IPV6.match(t) or IFNAME.match(t) else X for t in out]
    if head == 'authentication':                          # authentication password <ID> <パスワード> など
        out = out[:2] + ([X] if len(w) > 2 else [])
    return out


def leaky(t):
    """場所に関係なく伏せる形: メールの形のID、URL、鍵らしい長い文字列"""
    if '@' in t or '://' in t:
        return True
    if IPV4.match(t) or IPV6.match(t) or IFNAME.match(t):
        return False
    return len(t) >= 20 and bool(re.search(r'\d', t)) and bool(re.search(r'[A-Za-z]', t)) and not re.search(r'[-_]', t)


def mask(text):
    text = re.sub(r'\x1b\[[0-9;?]*[A-Za-z~]', '', text)
    res, unknown, n = [], set(), 0
    for line in re.split(r'\r\n|\n|\r', text):
        line = re.sub(r'^\s*--more--\s*', '', line.replace('\x08', ''), flags=re.I).rstrip()
        body = line.lstrip()
        ind = line[:len(line) - len(body)]
        w = body.split()
        if not w:
            continue
        if re.match(r'^\S+[#>](\s|$)', body):              # プロンプトの行。命令も含めて捨てる
            continue
        if body[0] == '!':                                 # 注釈。中身は決まった形だけ残す
            res.append(line if re.match(r'^!\s*(NEC|IX Series|Copyright|Compiled|Current time|Current config|Last|Startup|$)', body, re.I)
                       and not any(leaky(t) for t in w) else ind + '! ' + X)
            continue
        k = 1 if w[0] == 'no' and len(w) > 1 else 0
        if w[k].lower() in SAFE:
            m = words(w, w[k].lower())
        elif re.match(r'^(Current|Using|Building)\b', body) and ':' in body:
            m = w
        else:
            # 1語だけの行は、折り返した鍵の続きかもしれないので丸ごと伏せる
            known = len(w) > k + 1 and re.fullmatch(r'[a-z][a-z0-9-]{0,24}', w[k])
            unknown.add(w[k] if known else '(読めない行)')
            m = w[:k] + [w[k], X] if known else [X]
        n += m != w
        res.append(ind + ' '.join(m))
    return res, unknown, n


def read_paste():
    """貼り付けを画面に出さずに読む"""
    if not sys.stdin.isatty():
        return sys.stdin.read()
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    new = termios.tcgetattr(fd)
    new[3] &= ~termios.ECHO
    print('設定を貼り付けて Enter、続けて Ctrl+D を押してください(貼った文字は表示されません)', flush=True)
    termios.tcsetattr(fd, termios.TCSADRAIN, new)
    try:
        return sys.stdin.buffer.read().decode('utf-8', 'replace')
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def save(name, lines):
    os.makedirs(OUT, mode=0o700, exist_ok=True)
    os.chmod(OUT, 0o700)
    fd, tmp = tempfile.mkstemp(dir=OUT)                    # 本人だけが読める(0600)
    with os.fdopen(fd, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    path = os.path.join(OUT, name + '.masked.txt')
    os.replace(tmp, path)
    return path


def check(name):
    body = open(os.path.join(OUT, name + '.masked.txt')).read()
    print('確かめたい値(パスワードなど)を1つずつ入れてください。表示も保存もしません。空のまま Enter で終わり')
    bad = 0
    while True:
        v = getpass.getpass('値: ').strip()
        if not v:
            break
        hit = [i for i, l in enumerate(body.split('\n'), 1) if v.lower() in l.lower()]
        bad += bool(hit)
        print(f'  残っています: {hit[:5]} 行目' if hit else '  残っていません')
    print('伏せ残しがあります。Claude に行番号だけ伝えてください' if bad else 'おわり')
    return bad


def main(a):
    chk = '--check' in a
    a = [x for x in a if x != '--check']
    if len(a) != 1 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,40}', a[0]):
        sys.exit(__doc__)
    if chk:
        return 1 if check(a[0]) else 0
    lines, unknown, n = mask(read_paste())
    if not any(re.match(r'\s*interface\b', l) for l in lines):
        sys.exit('設定らしい行(interface)が見つかりません。何も保存していません')
    print(f'\n保存しました: {save(a[0], lines)}\n{len(lines)}行、うち{n}行を伏せました')
    if unknown:
        print('中身を全部伏せた命令:', ' '.join(sorted(unknown)))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
