# ルーターの設定を、秘密の値を伏せて保存する

NEC UNIVERGE IX の `show running-config` を貼り付けると、伏せた版だけを `~/router-config/<名前>.masked.txt` に保存します。元の文字は画面にもファイルにも残しません。

```
python3 ixmask.py ix2105            # 貼り付けて Enter、続けて Ctrl+D
python3 ixmask.py --check ix2105    # パスワードなどが残っていないか確かめる
```

- パスワード、鍵、SNMP のコミュニティ名、PPPoE の ID、ユーザー名などを伏せます。
- 知らない命令は、名前だけ残して中身を全部伏せます。
- 伏せた版にも IP アドレスや構成は残るので、このリポジトリには入れません。
