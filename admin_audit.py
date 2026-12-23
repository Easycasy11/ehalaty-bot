"""Real Telegram audit: every chat the bot is an administrator of.

Read-only. It collects every chat the bot has a record of (channels it was added
to, groups it serves, listing channels, the promo/gate/rotation lists), then asks
Telegram itself about each one: getChat for the type, title, username and invite
link, getChatMemberCount for the members, getChatMember for the bot's own status
and rights, and getChatAdministrators to prove the bot is on the admin list.

    python3 admin_audit.py                      # every known chat
    CHAT_IDS=-100123,@name python3 admin_audit.py   # only these

Run by .github/workflows/admin-audit.yml (dispatch only).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import bot

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
API = "https://api.telegram.org/bot%s/%s"
READ_ONLY = ("getme", "getchat", "getchatmember", "getchatmembercount", "getchatadministrators")


def api(method, **params):
    if method.lower() not in READ_ONLY:
        raise SystemExit("refused: %s is not read-only" % method)
    url = API % (TOKEN, method) + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            body = json.load(r)
        return body.get("result") if body.get("ok") else None, (body.get("description") or "")
    except urllib.error.HTTPError as exc:
        try:
            body = json.load(exc)
            return None, body.get("description") or str(exc.code)
        except Exception:
            return None, "http %s" % exc.code
    except Exception as exc:
        return None, str(exc)


def candidates(store):
    """chat id or @handle -> list of where it came from."""
    found = {}

    def add(key, source):
        if key in (None, "", 0):
            return
        key = str(key).strip()
        if not key:
            return
        found.setdefault(key, [])
        if source not in found[key]:
            found[key].append(source)

    for row in store._all("select chat_id, title, username from public.bot_channels_seen"):
        add(row.get("chat_id"), "channels_seen")
    for row in store._all("select chat_id, title from public.bot_group_settings"):
        add(row.get("chat_id"), "group_settings")
    for row in store._all("select distinct chat_id from public.listings where chat_id is not null"):
        add(row.get("chat_id"), "listing")
    for key in ("group_daily_chats", "group_rotation_chats", "promo_daily_channels"):
        row = store._one("select value from public.bot_kv where key = %s", (key,))
        if row:
            value = row.get("value")
            try:
                items = json.loads(value) if isinstance(value, str) else value
            except Exception:
                items = []
            for item in items or []:
                add(item, key)
    for key in ("gate_channels", "react_chats"):
        row = store._one("select value::text as v from public.app_settings where key = %s", (key,))
        if not row or not row.get("v"):
            continue
        try:
            items = json.loads(row["v"])
        except Exception:
            items = [row["v"]]
        if not isinstance(items, list):
            items = [items]
        for item in items:
            add(str(item).split("|")[0].strip(), key)
    for row in store._all("select handle, link from public.bot_top_channels"):
        add(row.get("handle"), "top_channels")
    return found


def main():
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is missing")
        return 1
    me, err = api("getMe")
    if not me:
        print("getMe failed: %s" % err)
        return 1
    bot_id = me["id"]
    print("bot: @%s (id %s)" % (me.get("username"), bot_id))

    only = [c.strip() for c in (os.environ.get("CHAT_IDS") or "").split(",") if c.strip()]
    store = bot.store
    found = candidates(store)
    if only:
        found = {c: found.get(c, ["asked"]) for c in only}

    admin_rows = []
    others = []
    seen_ids = set()
    for chat in sorted(found, key=lambda c: (not c.startswith("-"), c)):
        sources = ",".join(found[chat])
        info, err = api("getChat", chat_id=chat)
        if not info:
            others.append((chat, sources, "unreachable", err or "no chat"))
            print("CHAT %s | %s | UNREACHABLE: %s" % (chat, sources, err))
            time.sleep(0.2)
            continue
        resolved = info.get("id")
        if resolved in seen_ids:
            continue
        seen_ids.add(resolved)
        title = info.get("title") or info.get("username") or "?"
        kind = info.get("type")
        username = info.get("username")
        invite = info.get("invite_link")
        members, merr = api("getChatMemberCount", chat_id=chat)
        member_status, _ = api("getChatMember", chat_id=chat, user_id=bot_id)
        admins, aerr = api("getChatAdministrators", chat_id=chat)
        status = (member_status or {}).get("status")
        rights = (member_status or {})
        is_admin = status in ("administrator", "creator")
        on_list = bool(admins) and any(a.get("user", {}).get("id") == bot_id for a in admins)
        flags = " ".join(
            "%s=%s" % (name.replace("can_", ""), int(bool(rights.get(name))))
            for name in ("can_post_messages", "can_edit_messages", "can_delete_messages",
                         "can_pin_messages", "can_manage_chat", "can_invite_users",
                         "can_restrict_members", "can_promote_members")
            if rights.get(name) is not None)
        print("CHAT %s | %s | %s | %s%s | members=%s | BOT status=%s admin_list=%s | %s | from: %s"
              % (chat, kind, title, ("@" + username) if username else "-",
                 (" " + invite) if invite else "", members if members is not None else "?",
                 status, "yes" if on_list else "no", flags or "-", sources))
        if is_admin and on_list:
            admin_rows.append((chat, kind, title, username, invite, members or 0))
        else:
            others.append((chat, sources, status, (aerr or merr or "")))
        time.sleep(0.2)

    total = sum(r[5] for r in admin_rows)
    print("")
    print("ADMIN_TOTAL: %d chats | members together: %d" % (len(admin_rows), total))
    print("NOT_ADMIN_OR_UNREACHABLE: %d" % len(others))
    for row in others:
        print("   not-admin %s (%s): %s %s" % (row[0], row[1], row[2], row[3]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
