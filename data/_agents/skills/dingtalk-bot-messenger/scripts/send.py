#!/usr/bin/env python3
"""Send a message through a DingTalk robot (webhook), stdlib only.

Bots are declared in a TOML file that lives next to the skill
(`config.toml`, see `config.example.toml`). Each bot has a name, a webhook
url and an optional signing secret. This script signs the request with
HMAC-SHA256 when a secret is present, then POSTs a text message.

Usage examples:
    send.py --list
    send.py --bot dev --text "build passed"
    echo "deployed" | send.py --bot ops
    send.py --webhook https://oapi.dingtalk.com/robot/send?access_token=x --text hi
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


def build_payload(text):
    return {"msgtype": "text", "text": {"content": text}}


def post(url, payload):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_bot(args, bots):
    """Return (name, webhook, secret) honouring explicit overrides."""
    if args.webhook:
        return args.bot or "(adhoc)", args.webhook, args.secret

    if not bots:
        sys.exit(f"no bots configured in {args.config}; copy config.example.toml")

    if args.bot:
        want = args.bot.lower()
        hit = next((b for n, b in bots.items() if n.lower() == want), None)
        if hit is None:
            sys.exit(
                f"bot {args.bot!r} not found; available: "
                + ", ".join(sorted(bots))
            )
        name = hit["name"]
    elif len(bots) == 1:
        hit = next(iter(bots.values()))
        name = hit["name"]
    else:
        sys.exit(
            "multiple bots configured, pass --bot NAME; available: "
            + ", ".join(sorted(bots))
        )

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
    parser.add_argument("--list", action="store_true", help="list bot names and exit")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the resolved request without sending it",
    )
    args = parser.parse_args()

    bots = {}
    if not args.webhook:
        if not os.path.isfile(args.config):
            sys.exit(
                f"config not found: {args.config}\n"
                f"hint: cp {EXAMPLE_CONFIG} {args.config}"
            )
        bots = get_bots(load_config(args.config))

    if args.list:
        if not bots:
            print("(no bots configured)")
        for name in sorted(bots):
            has_secret = "yes" if bots[name].get("secret") else "no"
            print(f"{name}\tsecret={has_secret}")
        return

    if args.text == "-" or args.text is None:
        text = sys.stdin.read().strip()
    else:
        text = args.text
    if not text:
        sys.exit("empty message text")

    name, webhook, secret = resolve_bot(args, bots)
    url = signed_url(webhook, secret)
    payload = build_payload(text)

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
