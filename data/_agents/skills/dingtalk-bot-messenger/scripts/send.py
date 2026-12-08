#!/usr/bin/env python3
"""Send a message through a DingTalk robot (webhook), stdlib only.

Bots are declared in a TOML file that lives next to the skill
(`config.toml`, see `config.example.toml`). Each bot has a name, a webhook
url and an optional signing secret. This script signs the request with
HMAC-SHA256 when a secret is present, then POSTs a text or markdown message
(with optional @-mentions).

Usage examples:
    send.py --list
    send.py --bot dev --text "build passed"
    echo "deployed" | send.py --bot ops
    send.py --webhook https://oapi.dingtalk.com/robot/send?access_token=x --text hi
    send.py --bot dev --markdown --title "Deploy" --text "### OK\n- **db**: migrated"
    send.py --bot ops --text "look" --at-mobile 13800000000 --at-user alice,bob
    send.py --bot ops --markdown --text "@alice please check" --at-all
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import tomllib
import urllib.parse
import urllib.request

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join(SKILL_DIR, "config.toml")
EXAMPLE_CONFIG = os.path.join(SKILL_DIR, "config.example.toml")


def load_config(path):
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def get_bots(config):
    bots = config.get("bots") if isinstance(config, dict) else None
    result = {}
    for bot in bots or []:
        if not isinstance(bot, dict) or not bot.get("name"):
            continue
        result[str(bot["name"])] = bot
    return result


def get_default(config):
    """Name of the bot to use when --bot is not given (top-level `default`)."""
    val = config.get("default") if isinstance(config, dict) else None
    return str(val) if val else None


# --------------------------------------------------------------------------- #
# DingTalk request
# --------------------------------------------------------------------------- #
def signed_url(webhook, secret):
    if not secret:
        return webhook
    timestamp = str(round(time.time() * 1000))
    to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(secret.encode(), to_sign.encode(), hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(digest))
    sep = "&" if "?" in webhook else "?"
    return f"{webhook}{sep}timestamp={timestamp}&sign={sign}"


def split_csv(values):
    """Flatten repeatable/comma-separated arg values into a list of tokens."""
    out = []
    for value in values or []:
        out.extend(tok.strip() for tok in value.split(",") if tok.strip())
    return out


def default_title(text, limit=40):
    """Fallback markdown title: first non-empty line, markdown headings stripped."""
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line[:limit] + "…" if len(line) > limit else line
    return "通知"


def build_payload(text, msgtype="text", title=None, at_mobiles=(), at_user_ids=(),
                  is_at_all=False):
    """Build the webhook JSON body (see robot-message-type on open.dingtalk.com).

    A mention only takes effect when "@手机号"/"@userId" also appears inside the
    message body, so append any missing tokens.
    """
    at_mobiles = list(at_mobiles)
    at_user_ids = list(at_user_ids)
    extra = [f"@{m}" for m in at_mobiles if f"@{m}" not in text]
    extra += [f"@{u}" for u in at_user_ids if f"@{u}" not in text]
    if extra:
        text = text + " " + " ".join(extra)

    if msgtype == "markdown":
        payload = {
            "msgtype": "markdown",
            "markdown": {"title": title or default_title(text), "text": text},
        }
    else:
        payload = {"msgtype": "text", "text": {"content": text}}

    at = {}
    if at_mobiles:
        at["atMobiles"] = at_mobiles
    if at_user_ids:
        at["atUserIds"] = at_user_ids
    if is_at_all:
        at["isAtAll"] = True
    if at:
        payload["at"] = at
    return payload


def post(url, payload):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_bot(args, bots, default=None):
    """Return (name, webhook, secret).

    Precedence: explicit --webhook > --bot > config 'default' > lone bot.
    """
    if args.webhook:
        return args.bot or "(adhoc)", args.webhook, args.secret

    if not bots:
        sys.exit(f"no bots configured in {args.config}; copy config.example.toml")

    def find(name):
        return next((b for n, b in bots.items() if n.lower() == name.lower()), None)

    if args.bot:
        hit = find(args.bot)
        if hit is None:
            sys.exit(f"bot {args.bot!r} not found; available: " + ", ".join(sorted(bots)))
    elif default:
        hit = find(default)
        if hit is None:
            sys.exit(
                f"default bot {default!r} not found; available: "
                + ", ".join(sorted(bots))
            )
    elif len(bots) == 1:
        hit = next(iter(bots.values()))
    else:
        sys.exit(
            "no bot selected; pass --bot NAME or set default = \"NAME\" in "
            + args.config
            + "; available: "
            + ", ".join(sorted(bots))
        )

    name = hit["name"]
    webhook = hit.get("webhook")
    if not webhook:
        sys.exit(f"bot {name!r} has no webhook set")
    return name, webhook, hit.get("secret")


def main():
    parser = argparse.ArgumentParser(
        description="Send a message through a DingTalk robot"
    )
    parser.add_argument(
        "-c",
        "--config",
        default=os.environ.get("DINGTALK_CONFIG", DEFAULT_CONFIG),
        help="path to bot config toml (default: skill config.toml)",
    )
    parser.add_argument(
        "-b",
        "--bot",
        default=os.environ.get("DINGTALK_BOT"),
        help="bot name from the config file",
    )
    parser.add_argument("-w", "--webhook", help="override webhook url")
    parser.add_argument("-s", "--secret", help="override signing secret")
    parser.add_argument(
        "-t",
        "--text",
        help="message text; '-' or omitted reads from stdin",
    )
    parser.add_argument(
        "-M",
        "--markdown",
        action="store_true",
        help="send msgtype=markdown (title + markdown-subset text)",
    )
    parser.add_argument(
        "--title",
        help="markdown title shown in the session list (default: first line)",
    )
    parser.add_argument(
        "--at-mobile",
        action="append",
        metavar="NUM",
        help="mobile to @, repeatable or comma-separated",
    )
    parser.add_argument(
        "--at-user",
        action="append",
        metavar="USERID",
        help="userId to @, repeatable or comma-separated",
    )
    parser.add_argument("--at-all", action="store_true", help="@ everyone")
    parser.add_argument("--list", action="store_true", help="list bot names and exit")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the resolved request without sending it",
    )
    args = parser.parse_args()

    bots = {}
    default = None
    if not args.webhook:
        if not os.path.isfile(args.config):
            sys.exit(
                f"config not found: {args.config}\n"
                f"hint: cp {EXAMPLE_CONFIG} {args.config}"
            )
        config = load_config(args.config)
        bots = get_bots(config)
        default = get_default(config)

    if args.list:
        if not bots:
            print("(no bots configured)")
        for name in sorted(bots):
            has_secret = "yes" if bots[name].get("secret") else "no"
            tag = "\tdefault" if default and name.lower() == default.lower() else ""
            print(f"{name}\tsecret={has_secret}{tag}")
        return

    if args.text == "-" or args.text is None:
        text = sys.stdin.read().strip()
    else:
        text = args.text
    if not text:
        sys.exit("empty message text")

    name, webhook, secret = resolve_bot(args, bots, default)
    if args.title and not args.markdown:
        sys.exit("--title requires --markdown")
    url = signed_url(webhook, secret)
    payload = build_payload(
        text,
        msgtype="markdown" if args.markdown else "text",
        title=args.title,
        at_mobiles=split_csv(args.at_mobile),
        at_user_ids=split_csv(args.at_user),
        is_at_all=args.at_all,
    )

    if args.dry_run:
        print(f"bot: {name}")
        print(f"url: {url}")
        print(f"payload: {json.dumps(payload, ensure_ascii=False)}")
        return

    try:
        result = post(url, payload)
    except Exception as exc:  # network / http errors
        sys.exit(f"send failed for bot {name!r}: {exc}")

    if result.get("errcode") == 0:
        print(f"sent via {name}")
    else:
        sys.exit(f"dingtalk rejected message for bot {name!r}: {result}")


if __name__ == "__main__":
    main()
