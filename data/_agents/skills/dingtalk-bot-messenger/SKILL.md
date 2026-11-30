---
name: dingtalk-bot-messenger
description: >-
  通过钉钉群机器人 webhook 发送消息/通知。当用户说“用钉钉机器人A发条通知/消息”
  “把这条结果发到钉钉”“发个钉钉提醒/告警”“dingtalk notify”等，想把文本推送到
  已配置的机器人时使用。机器人（name / webhook / 可选 secret）放在同目录的 TOML 配置里，按名字选用。
---

# DingTalk Bot Messenger

Send a text message to a DingTalk group through a custom robot webhook. Self
contained: a stdlib-only Python script plus a small TOML config. The robot
(webhook + optional signing secret) is looked up by name from the config.

## Layout

```
dingtalk-bot-messenger/
├── SKILL.md
├── .gitignore                 # keeps config.toml out of version control
├── config.example.toml        # template, safe to commit
└── scripts/send.py            # stdlib only (tomllib, hmac, hashlib, urllib)
```

## Configure bots (first time)

Real credentials live in `config.toml` next to `SKILL.md`. It is gitignored, so
create it once from the template and edit:

```bash
SKILL_DIR="$(dirname "$(readlink -f <this-skill>/SKILL.md)")"   # skill folder
cp "$SKILL_DIR/config.example.toml" "$SKILL_DIR/config.toml"
$EDITOR "$SKILL_DIR/config.toml"
```

Format — one `[[bots]]` table per robot. `name` and `webhook` are required;
`secret` is only needed when the robot uses the "加签 / sign" security setting:

```toml
[[bots]]
name    = "dev"
webhook = "https://oapi.dingtalk.com/robot/send?access_token=xxxx"
secret  = "SECxxxx"

[[bots]]
name    = "ops"
webhook = "https://oapi.dingtalk.com/robot/send?access_token=yyyy"
# no secret => unsigned robot
```

If `config.toml` is missing, tell the user to create it from the example — never
commit real webhook tokens.

## Send a message

When the user says something like "通过 dingtalk 机器人 dev 发一条：构建通过":

```bash
python3 "$SKILL_DIR/scripts/send.py" --bot dev --text "构建通过"
```

Common invocations:

```bash
send.py --list                         # show configured bot names
send.py --bot dev --text "hi"          # send to a named bot
echo "result" | send.py --bot ops      # message from stdin
send.py --text "hi"                    # only one bot configured -> auto pick
send.py --bot dev --text "hi" --dry-run  # show url+payload, do not send
send.py -w "$WEBHOOK" -s "$SECRET" -t "hi"  # ad-hoc, ignore config
```

Key flags: `-b/--bot` name · `-t/--text` message (`-` or omitted ⇒ stdin) ·
`-w/--webhook` / `-s/--secret` overrides · `-c/--config` path · `--list` ·
`--dry-run`. Env vars `DINGTALK_BOT` and `DINGTALK_CONFIG` are also honoured.
On success it prints `sent via <name>` and exits 0; non-zero + message on error.

## curl fallback (no signing)

For a robot that does not use the signing secret (keyword/IP allowlist only),
plain curl works — put the text in the `text.content` field:

```bash
curl -sS -X POST "$WEBHOOK" -H 'Content-Type: application/json' \
  -d '{"msgtype":"text","text":{"content":"hello"}}'
```

If the robot has 加签 enabled you cannot hand-build `timestamp`/`sign` in
bash — use `scripts/send.py`, which signs with HMAC-SHA256 for you.

## Behaviour notes

- Message type is `text` (keep it simple); mention users via `@工号` inside the
  text only if the bot is configured for it.
- The script checks the DingTalk response `errcode`; a non-zero `errcode` (bad
  sign, keyword mismatch, rate limit) is reported as an error.
- Only the Python standard library is used, so no `pip install` is needed.
