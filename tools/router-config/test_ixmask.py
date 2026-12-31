"""python3 -m unittest で動かす。値はすべて作り物"""
import re, unittest
import ixmask

CONF = '''Router(config)# show running-config
! NEC Portable Internetwork Core Operating System Software
! IX Series IX2105 (magellan-sec) Software, Version 10.2.42, RELEASE SOFTWARE
! memo SEKRET00
Current configuration : 1167 bytes
hostname ix2105
timezone +09 00
username admin password hash SEKRET01 administrator
username mon password plain 1 SEKRET02 monitor
ip ufs-cache enable
ip route default Tunnel0.0
ip route 192.168.101.0/24 192.168.0.252
ip access-list web permit ip src 192.168.0.0/24 dest any
ike proposal ikeprop encryption aes-256 hash sha2-256 group 2048-bit
ike policy ikepol peer 203.0.113.1 key SEKRET03 ikeprop
ikev2 authentication psk id keyid SEKRET04 key char SEKRET05
bridge irb enable
service password-encryption
no bridge 1 bridge ip
snmp-agent ip enable
snmp-agent ip community SEKRET06 access-list web
snmp-agent ip host 192.168.108.9 SEKRET07 version 1 trap
http-server username SEKRET08 secret-password SEKRET09
http-server ip enable
nm account SEKRET10 password plain SEKRET11
nm ddns hostname SEKRET12
pki certificate import SEKRET13
sekret22wrapped
MIIBszCCSEKRET14abcdefghijklmnop0123456789==
system-new-thing SEKRET15
ddns enable
ppp profile internet
  authentication myname SEKRET16@so-net.example
  authentication password SEKRET16@so-net.example SEKRET17
ppp profile p2
  authentication myname SEKRET18
router bgp 64512
  neighbor 192.168.108.1 remote-as 64513
  neighbor 192.168.108.1 password SEKRET19
ddns profile x
  url http://dyn.example/up?h=SEKRET20
  query hostname=a&password=SEKRET21
device GigaEthernet1
  vlan-group 1 port 1 2
interface GigaEthernet0.0
  no ip address
  bridge-group 1
interface GigaEthernet1:1.0
  encapsulation dot1q 108 tpid 8100
  description k8s
  ip address 192.168.108.254/24
  ipv6 address 240b:252:1:2::1/64
  ip ospf authentication-key SEKRET23
  ip ospf message-digest-key 1 md5 SEKRET24
  vrrp 1 ip 192.168.0.250
  vrrp 1 authentication SEKRET25
interface BVI0
  ip address 192.168.0.254/24
  bridge-group 1
--More-- interface Loopback0.0
  no ip address
interface Tunnel0.0
  tunnel mode map-e
  ip address map-e
Router(config)# '''


class T(unittest.TestCase):
    def setUp(self):
        self.l, self.u, self.n = ixmask.mask(CONF.replace('\n', '\r\n'))
        self.s = '\n'.join(self.l)

    def test_no_secret_left(self):
        self.assertEqual(re.findall(r'(?i)SEKRET\d\d', self.s), [])

    def test_design_info_kept(self):
        for x in ('ip ufs-cache enable', 'service password-encryption', '  vrrp 1 ip 192.168.0.250', 'no bridge 1 bridge ip', 'ip route 192.168.101.0/24 192.168.0.252',
                  '  vlan-group 1 port 1 2', '  encapsulation dot1q 108 tpid 8100', '  ip address 192.168.108.254/24',
                  '  ipv6 address 240b:252:1:2::1/64', '  neighbor 192.168.108.1 remote-as 64513', '  bridge-group 1',
                  '  tunnel mode map-e', 'interface GigaEthernet1:1.0', 'interface Loopback0.0', 'interface BVI0',
                  'ike proposal ikeprop encryption aes-256 hash sha2-256 group 2048-bit'):
            self.assertIn(x, self.l)

    def test_unknown_command_hidden(self):
        self.assertIn('system-new-thing', self.u)
        self.assertIn('system-new-thing ****', self.l)


if __name__ == '__main__':
    unittest.main()
