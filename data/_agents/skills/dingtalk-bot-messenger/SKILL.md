---
name: dingtalk-bot-messenger
description: >-
  通过钉钉群机器人 webhook 发送消息/通知。当用户说“用钉钉机器人A发条通知/消息”
  “把这条结果发到钉钉”“发个钉钉提醒/告警”“dingtalk notify”等，想把文本推送到
  已配置的机器人时使用。机器人（name / webhook / 可选 secret）放在同目录的 TOML 配置里，按名字选用。
---

# DingTalk Bot Messenger

Send a text or markdown message to a DingTalk group through a custom robot
webhook. Self contained: a stdlib-only Python script plus a small TOML config.
The robot (webhook + optional signing secret) is looked up by name from the
config.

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

Format — one `[[bots]]` table per robot (`name` + `webhook` required; `secret`
only when the robot uses "加签 / sign"). An optional top-level `default` names
the bot used when no `--bot` is given:

```toml
default = "dev"          # used when --bot is omitted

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

When the user names a robot ("通过 dingtalk 机器人 dev 发一条：构建通过"):

```bash
python3 "$SKILL_DIR/scripts/send.py" --bot dev --text "构建通过"
```

When they don't name one ("发条钉钉通知：xxx"), omit `--bot` — the config
`default` is used (or the lone bot if only one is defined):

```bash
python3 "$SKILL_DIR/scripts/send.py" --text "构建通过"
```

Common invocations:

```bash
send.py --list                         # show bot names (default is tagged)
send.py --bot dev --text "hi"          # send to a named bot
send.py --text "hi"                    # no --bot => config default (or lone bot)
echo "result" | send.py --bot ops      # message from stdin
send.py --text "hi" --dry-run          # show url+payload, do not send
send.py -w "$WEBHOOK" -s "$SECRET" -t "hi"  # ad-hoc, ignore config
send.py --bot dev --markdown --title "Deploy" --text $'### ok\n- **db**: migrated'
send.py --bot ops --text "check" --at-mobile 138xxxx --at-user alice,bob
send.py --bot ops --markdown --text "停机维护" --at-all
```

Key flags: `-b/--bot` name · `-t/--text` message (`-` or omitted ⇒ stdin) ·
`-M/--markdown` send as markdown · `--title` markdown title (default: first
line) · `--at-mobile` / `--at-user` (repeatable or comma-separated) ·
`--at-all` · `-w/--webhook` / `-s/--secret` overrides · `-c/--config` path ·
`--list` · `--dry-run`. Bot selection precedence: `--bot` › config `default` ›
the only bot.
Env vars `DINGTALK_BOT` and `DINGTALK_CONFIG` are also honoured. On success it
prints `sent via <name>` and exits 0; non-zero + message on error.

## curl fallback (no signing)

For a robot that does not use the signing secret (keyword/IP allowlist only),
plain curl works — put the text in the `text.content` field:

```bash
curl -sS -X POST "$WEBHOOK" -H 'Content-Type: application/json' \
  -d '{"msgtype":"text","text":{"content":"hello"}}'
```

Markdown + @人 via raw JSON (`at` is a sibling of `msgtype`; the `@手机号` /
`@userId` token must also appear inside the body for the mention to render):

```bash
curl -sS -X POST "$WEBHOOK" -H 'Content-Type: application/json' -d '{
  "msgtype": "markdown",
  "markdown": {"title": "巡检", "text": "### 巡检 @alice\n- cpu **ok**"},
  "at": {"atUserIds": ["alice"], "isAtAll": false}
}'
```

If the robot has 加签 enabled you cannot hand-build `timestamp`/`sign` in
bash — use `scripts/send.py`, which signs with HMAC-SHA256 for you.

## Behaviour notes

- Message types: `text` (default) and `markdown` (`-M`). Mentions via
  `--at-mobile/--at-user/--at-all` nest under an `at` object; if an `@手机号` /
  `@userId` token is missing from the body the script appends it (required by
  DingTalk for the @ to render). Reference:
  <https://open.dingtalk.com/document/development/robot-message-type>
- Markdown supports only a **subset**: headings `#`–`######`, bold, italic,
  blockquote, links, images by URL (`![](https://…)`), ordered/unordered
  lists. No code fences / syntax highlighting, no tables — for logs prefer
  plain `text`.
- The script checks the DingTalk response `errcode`; a non-zero `errcode` (bad
  sign, keyword mismatch, rate limit) is reported as an error.
- Only the Python standard library is used, so no `pip install` is needed.
