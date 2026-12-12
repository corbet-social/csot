#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["telethon==1.45.0"]
# ///
"""csot: Telegram bot management and notices from the command line.

Every identity comes from the environment (see README.md). Nothing is read
from or written to a file of ours: values that the tool creates (a bot token,
a login session) are printed once on standard output for the caller to store;
progress and messages go to standard error.
"""
import argparse
import asyncio
import json
import mimetypes
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid

BOT_TOKEN_PREFIX = "TELEGRAM_BOT_TOKEN_"


def default_pending():
    # Holds the half-finished login (session and code hash) between `login start` and `login finish`.
    return os.environ.get("TELEGRAM_LOGIN_STATE") or os.path.join(tempfile.gettempdir(), f"csot-login-{os.getuid()}.json")


def die(msg):
    print(f"telegram: {msg}", file=sys.stderr)
    sys.exit(1)


def say(msg):
    print(msg, file=sys.stderr)


def env(name, required=True):
    value = os.environ.get(name, "").strip()
    if not value and required:
        die(f"the environment variable {name} is not set")
    return value or None


# -- the bots we know, by their environment variables ---------------------------------------------
def env_key(username):
    return BOT_TOKEN_PREFIX + re.sub(r"[^A-Za-z0-9]", "_", username.lstrip("@")).upper()


def own_bots():
    """Usernames (upper-cased, as the variable names carry them) of every bot with a token in the environment."""
    return sorted(k[len(BOT_TOKEN_PREFIX):] for k in os.environ if k.startswith(BOT_TOKEN_PREFIX) and os.environ[k].strip())


def own_bot(username):
    username = username.lstrip("@")
    if not env(env_key(username), required=False):
        die(f"no token for @{username}: set {env_key(username)}")
    return username


def multipart(fields, files):
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, path in files.items():
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as f:
            body = f.read()
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{os.path.basename(path)}"\r\n'
                     f"Content-Type: {mime}\r\n\r\n".encode() + body + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def form_fields(params):
    return {k: (json.dumps(v) if isinstance(v, (list, dict, bool)) else str(v)) for k, v in params.items()}


def bot_api(username, method, files=None, **params):
    token = env(env_key(own_bot(username)))
    fields = form_fields(params)
    if files:
        data, headers = multipart(fields, files)
    else:
        data, headers = urllib.parse.urlencode(fields).encode(), {}
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        out = json.load(e)
    if not out.get("ok"):
        die(f"{method}: {out.get('description')}")
    return out["result"]


def manager():
    return env("TELEGRAM_MANAGER_BOT").lstrip("@")


def bot_id(username):
    return bot_api(username, "getMe")["id"]


def owner_id():
    return env("TELEGRAM_OWNER_ID")


# -- the user account (it talks only to @BotFather, our bots and Saved Messages) -------------------
def user_client(session=None):
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    return TelegramClient(StringSession(env("TELEGRAM_SESSION") if session is None else session),
                          int(env("TELEGRAM_API_ID")), env("TELEGRAM_API_HASH"), flood_sleep_threshold=600)


async def botfather(*messages, expect):
    """One @BotFather conversation, exactly once; a rate limit stops the command."""
    async with user_client() as client:
        async with client.conversation("BotFather", timeout=30) as conv:
            for m in messages:
                await conv.send_message(m)
                text = (await conv.get_response()).raw_text or ""
                limited = re.search(r"too many attempts.*?(\d+)\s*seconds", text, re.I | re.S)
                if limited:
                    die(f"@BotFather is rate-limiting; wait at least {limited.group(1)}s (do not retry sooner)")
                await asyncio.sleep(2)
    if not re.search(expect, text, re.I | re.S):
        die(f"@BotFather answered unexpectedly: {text[:300]}")


async def start_for_owner(username):
    async with user_client() as client:
        await client.send_message(own_bot(username), "/start")


def parse_commands(spec):
    """'a - First; b - Second' becomes the list of command objects the Bot API takes."""
    return [dict(zip(("command", "description"), [p.strip() for p in c.split(" - ", 1)]))
            for c in spec.split(";") if c.strip()]


# -- commands ---------------------------------------------------------------------------------------
async def cmd_login(a):
    from telethon.errors import SessionPasswordNeededError
    pending_path = default_pending()
    if a.step == "start":
        client = user_client(session="")
        await client.connect()
        sent = await client.send_code_request(env("TELEGRAM_PHONE"))
        fd = os.open(pending_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"session": client.session.save(), "hash": sent.phone_code_hash}, f)
        await client.disconnect()
        say("A login code was sent to the account's Telegram. Then: telegram login finish CODE [--password PW]")
        return
    try:
        with open(pending_path) as f:
            pending = json.load(f)
    except OSError:
        die("no pending login; run: telegram login start")
    client = user_client(session=pending["session"])
    await client.connect()
    try:
        await client.sign_in(env("TELEGRAM_PHONE"), a.code, phone_code_hash=pending["hash"])
    except SessionPasswordNeededError:
        if not a.password:
            die("this account has a 2FA password: telegram login finish CODE --password PW")
        await client.sign_in(password=a.password)
    me = await client.get_me()
    session = client.session.save()
    os.unlink(pending_path)
    await client.disconnect()
    say(f"logged in as {me.first_name} (@{me.username}, id {me.id}); store the session as TELEGRAM_SESSION")
    print(session)


async def cmd_bots(a):
    mgr = env("TELEGRAM_MANAGER_BOT", required=False)
    mgr = mgr.lstrip("@").upper() if mgr else None
    for name in own_bots():
        print(f"@{name}" + ("  (manager)" if name == mgr else ""))


async def cmd_bot(a):
    act = a.action
    if act == "create":
        from telethon.tl import functions
        username = a.username.lstrip("@")
        if not username.lower().endswith("bot"):
            die("Telegram requires bot usernames to end in 'bot'")
        if not bot_api(manager(), "getMe").get("can_manage_bots"):
            die(f"@{manager()} lacks Bot Management Mode (enable it once in @BotFather)")
        async with user_client() as client:
            await client(functions.bots.CheckUsernameRequest(username=username))
            created = await client(functions.bots.CreateBotRequest(
                name=a.display_name, username=username, manager_id=await client.get_input_entity(manager())))
        token = bot_api(manager(), "getManagedBotToken", user_id=created.id)
        bot_api(manager(), "setManagedBotAccessSettings", user_id=created.id, is_access_restricted=True)
        os.environ[env_key(username)] = token
        await start_for_owner(username)
        say(f"created @{username} (managed by @{manager()}, owner only); store the token as {env_key(username)}")
        print(token)
    elif act == "delete":
        username = a.username.lstrip("@")
        await botfather("/deletebot", f"@{username}", "Yes, I am totally sure.", expect=r"deleted|Done")
        say(f"deleted @{username}; discard its token ({env_key(username)})")
    elif act == "start":
        await start_for_owner(a.username)
        say(f"started @{own_bot(a.username)} for the owner")
    elif act == "rotate":
        username = own_bot(a.username)
        token = bot_api(manager(), "replaceManagedBotToken", user_id=bot_id(username))
        say(f"@{username} has a new token; store it as {env_key(username)}")
        print(token)
    elif act == "access":
        username = own_bot(a.username)
        params = {"user_id": bot_id(username), "is_access_restricted": not a.open}
        if a.allow:
            params["added_user_ids"] = [int(x) for x in a.allow]
        bot_api(manager(), "setManagedBotAccessSettings", **params)
        say(f"@{username}: " + ("open to everyone" if a.open else f"owner only{' + ' + ', '.join(a.allow) if a.allow else ''}"))
    elif act == "info":
        username = own_bot(a.username)
        me = bot_api(username, "getMe")
        print(json.dumps({k: me.get(k) for k in ("id", "username", "first_name", "can_manage_bots", "can_join_groups")}))
        try:
            print(json.dumps(bot_api(manager(), "getManagedBotAccessSettings", user_id=me["id"])))
        except SystemExit:
            say("(not managed by the manager)")
    elif act == "set":
        username = own_bot(a.username)
        if a.name is not None:
            bot_api(username, "setMyName", name=a.name)
        if a.description is not None:
            bot_api(username, "setMyDescription", description=a.description)
        if a.about is not None:
            bot_api(username, "setMyShortDescription", short_description=a.about)
        if a.commands is not None:
            bot_api(username, "setMyCommands", commands=parse_commands(a.commands))
        say(f"@{username} updated")
    elif act == "photo":
        username = own_bot(a.username)
        if not a.image.lower().endswith((".jpg", ".jpeg")):
            die("profile photos must be JPG")
        bot_api(username, "setMyProfilePhoto", files={"pic": a.image}, photo={"type": "static", "photo": "attach://pic"})
        say(f"@{username} has a new profile photo")
    elif act == "menu":
        username = own_bot(a.username)
        button = {"type": "web_app", "text": a.text, "web_app": {"url": a.url}} if a.url else {"type": "default"}
        bot_api(username, "setChatMenuButton", menu_button=button)
        say(f"@{username} menu button: " + (f"{a.text} -> {a.url}" if a.url else "default"))


async def cmd_send(a):
    if a.bot:
        chat = a.to or owner_id()
        msg = bot_api(a.bot, "sendMessage", chat_id=chat, text=a.text, disable_web_page_preview=True)
        say(f"sent as @{own_bot(a.bot)} to {chat} (message {msg['message_id']})")
        return
    if a.to and a.to not in ("me", "self"):
        die("as the account, messages go only to Saved Messages (--to me); use --bot for anything else")
    async with user_client() as client:
        await client.send_message("me", a.text)
    say("sent to the account's Saved Messages")


async def cmd_updates(a):
    for u in bot_api(a.bot, "getUpdates", limit=a.n)[-a.n:]:
        m = u.get("message") or u.get("edited_message") or {}
        who = (m.get("from") or {}).get("username") or (m.get("from") or {}).get("first_name")
        print(f"chat {m.get('chat', {}).get('id')} from {who}: {m.get('text', '')[:120]}")


def build_parser():
    p = argparse.ArgumentParser(prog="telegram", description="Telegram bot management and notices (see README.md).")
    sub = p.add_subparsers(dest="cmd", required=True)
    login = sub.add_parser("login", help="log the account in: start, then finish CODE (prints the session)")
    login.add_argument("step", choices=["start", "finish"])
    login.add_argument("code", nargs="?")
    login.add_argument("--password")
    sub.add_parser("bots", help="list the bots that have a token in the environment")
    bot = sub.add_parser("bot", help="create/delete/start/rotate/access/info/set/photo/menu")
    bot.add_argument("action", choices=["create", "delete", "start", "rotate", "access", "info", "set", "photo", "menu"])
    bot.add_argument("username")
    bot.add_argument("display_name", nargs="?", help="create: the bot's name")
    bot.add_argument("image", nargs="?", help="photo: a JPG file")
    for opt in ("--name", "--description", "--about", "--commands", "--text", "--url"):
        bot.add_argument(opt)
    bot.add_argument("--allow", nargs="*", help="access: extra user ids besides the owner")
    bot.add_argument("--open", action="store_true", help="access: anyone may use it")
    se = sub.add_parser("send", help="as a bot (default to the owner) or to Saved Messages")
    se.add_argument("text")
    se.add_argument("--bot")
    se.add_argument("--to")
    up = sub.add_parser("updates", help="latest messages a bot received")
    up.add_argument("--bot", required=True)
    up.add_argument("-n", type=int, default=10)
    return p


def main():
    a = build_parser().parse_args()
    if a.cmd == "bot" and a.action == "photo":
        a.image = a.image or a.display_name
    asyncio.run({"login": cmd_login, "bots": cmd_bots, "bot": cmd_bot, "send": cmd_send, "updates": cmd_updates}[a.cmd](a))


if __name__ == "__main__":
    main()
