#!/bin/sh
# lp-watch の隣に、通知と Zabbix の読み取りコマンドを入れる。root は不要。既存のサービスや lp-watch 本体は変えない。
# 外すとき: systemctl --user disable --now lp-notify.timer
set -eu
cd "$(dirname "$0")"
python3 test_lp_notify.py >/dev/null
mkdir -p ~/lp-watch ~/.local/bin ~/.config/systemd/user ~/.config/lp-watch/webhooks
chmod 700 ~/.config/lp-watch ~/.config/lp-watch/webhooks
install -m 644 lp_notify.py lp_zabbix.py ~/lp-watch/
printf '#!/bin/sh\nexec python3 "$HOME/lp-watch/lp_notify.py" "$@"\n' > ~/.local/bin/lp-notify
printf '#!/bin/sh\nexec python3 "$HOME/lp-watch/lp_zabbix.py" "$@"\n' > ~/.local/bin/lp-zabbix
chmod +x ~/.local/bin/lp-notify ~/.local/bin/lp-zabbix
cat > ~/.config/systemd/user/lp-notify.service <<'U'
[Unit]
Description=見守りの通知と書き出し(1回分)

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 %h/lp-watch/lp_notify.py run
TimeoutStartSec=100
Nice=10
U
cat > ~/.config/systemd/user/lp-notify.timer <<'U'
[Unit]
Description=見守りの通知と書き出し(2分おき)

[Timer]
OnActiveSec=30s
OnUnitActiveSec=2min
AccuracySec=10s

[Install]
WantedBy=timers.target
U
systemctl --user daemon-reload
systemctl --user enable --now lp-notify.timer
systemctl --user start lp-notify.service
"$HOME/.local/bin/lp-notify" preview | head -12
