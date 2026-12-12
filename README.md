# csot

<!-- ccid:security:begin (rendered by ccid render; do not edit by hand) -->
**Security and dependencies:** watched by Renovate (with OSV vulnerability alerts); an update is merged only when its tests pass. See the [security policy](SECURITY.md).
<!-- ccid:security:end -->

Telegram for the `cso` family: bot management and notices from the command line.

| | |
|---|---|
| Family | social (`cso`), letter `t`, Telegram |
| Does | creates, configures and deletes Telegram bots, sets who may use them, sends notices as a bot or to the account's Saved Messages, shows what a bot received |
| Language | Python today (one script, `telegram.py`, on Telethon 1.45.0 run by `uv`); see "Rust" below |
| Licence | LGPL-3.0-only WITH LGPL-3.0-linking-exception, see `LICENSE.md` |

## This is the moved Python tool

The house rule is that common code is Rust. This repository holds the Telegram tool as it
was written (Python, run with `uv`), moved here unchanged in behaviour so that it has a
home by family and letter. It has not been ported.

What a Rust port takes:

- the Bot API part (`sendMessage`, `getUpdates`, `setMy*`, `setChatMenuButton`, the managed-bot
  calls) is plain HTTPS with form or multipart bodies: any HTTP client crate does it;
- the user-account part (`bots.createBot`, the @BotFather conversation, the login with code and
  2FA password, the session string) needs a Telegram MTProto client crate; this is the one
  real dependency to choose and check, because the whole account part rests on it;
- the `cso` contract (publish, status, remove) is not part of this tool: it manages bots and
  sends notices, and is not yet a publisher adapter.

## Settings

Everything comes from the environment; no file is read or written. Names and values below
are invented examples.

| Variable | Needed for | Example |
|---|---|---|
| `TELEGRAM_OWNER_ID` | the default recipient of `send --bot` | `123456789` |
| `TELEGRAM_MANAGER_BOT` | the manager bot that owns every managed bot (it needs Bot Management Mode, enabled once in @BotFather) | `example_manager_bot` |
| `TELEGRAM_BOT_TOKEN_<USERNAME>` | one variable per bot, the username upper-cased | `TELEGRAM_BOT_TOKEN_EXAMPLE_NOTICE_BOT=0000000000:example-token` |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | the user account (from my.telegram.org) | `12345`, `0123456789abcdef0123456789abcdef` |
| `TELEGRAM_PHONE` | `login start` | `+410000000` |
| `TELEGRAM_SESSION` | every command that uses the account | the string `login finish` prints |
| `TELEGRAM_LOGIN_STATE` | optional: where the half-finished login is kept (mode 0600) | default: a file in the system temporary directory |

How the values reach the environment is the caller's business. Values the tool creates
(a bot token from `bot create` or `bot rotate`, the session from `login finish`) are printed
once on standard output and nothing else is printed there; messages go to standard error.
It never writes them anywhere, so the caller stores them.

## Commands

| Command | What |
|---|---|
| `bots` | list the bots that have a token in the environment |
| `bot create USERNAME "Name"` | managed bot through the official API; owner-only access; prints the token |
| `bot info USERNAME` | getMe and access settings |
| `bot access USERNAME [--allow ID ...] [--open]` | who may use it (the owner always) |
| `bot rotate USERNAME` | new token (managed bots), printed |
| `bot set USERNAME --name/--description/--about/--commands "a - A; b - B"` | profile |
| `bot photo USERNAME FILE.jpg` | profile photo |
| `bot menu USERNAME --text T --url URL` | menu button opening a Mini App (HTTPS); without `--url`: the default button |
| `bot start USERNAME` | press Start as the account, so the bot may message it |
| `bot delete USERNAME` | one @BotFather attempt |
| `send TEXT [--bot USERNAME] [--to CHAT]` | as a bot (default to the owner), or without `--bot` to Saved Messages |
| `updates --bot USERNAME [-n N]` | what a bot received |
| `login start` / `login finish CODE [--password PW]` | log the account in; `finish` prints the session |

Run it as `./telegram.py --help` (needs `uv`).

## Build, release and deployment

There is nothing to build: `telegram.py` is one script with its dependency declared inline, and `uv` fetches it on the first run. No release is published yet (the version is the commit of the script); until the Rust port exists, a deployment takes the script from a tagged commit, pinned by that commit's hash, and supplies the settings above from its own secret store. The changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Rules the tool keeps

- It never retries against @BotFather: its rate limit grows with every attempt. The tool tries
  once and says how long to wait.
- Telethon waits out FLOOD_WAIT; Bot API errors stop the command. Nothing loops.
- The account talks only to @BotFather, our own bots and Saved Messages.
- Tokens and the session are never put in a message, only on standard output where asked.

## Test

```sh
python3 -I -m unittest discover -s tests   # no network, no credentials
```

## Contributing and contact

Open an issue or a pull request on the copy you found this repository on. Changes are taken
into the primary (Forgejo) after review. This repository publishes no personal contact
addresses; contact goes through the issue tracker.
