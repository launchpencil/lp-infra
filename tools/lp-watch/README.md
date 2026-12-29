# lp-watch の通知と読み取り

lp-maint で3分おきに動く見守り(`lp-watch`)の結果を、人と Claude の両方に届けるための道具です。サーバーには何も変更を加えません。

| 道具 | 役目 |
|---|---|
| `lp_notify.py` | 異常と復旧を Discord か Slack の Webhook に送る。同じ内容を Google Drive のファイル1つに書き出す |
| `lp_zabbix.py` | Zabbix を読むだけのコマンド(`lp-zabbix`)。`*.get` しか呼べない |
| `install.sh` | lp-maint に入れる。root は不要 |

- 同じ障害は1回だけ知らせ、復旧は10分続けて正常になってから知らせます。
- 外からだけつながらないとき(回線・DNS・ルーター側)は、サイトが何件でも1件にまとめ、家の中の障害と分けます。
- 回線が切れて送れなかった通知は、つながってから送ります。
- 家ごと止まったときは、ここからは送れません。Drive のファイルの時刻が古いことで、外から分かります。

設定は `~/.config/lp-watch/` に置き、このリポジトリには入れません。送り先は `webhooks/` にファイルを足すと増やせます。

```
( umask 077; read -rs U; printf %s "$U" > ~/.config/lp-watch/webhooks/discord )
lp-notify test
```
