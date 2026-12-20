"""The contest announcement: one text, the channels the daily rotation posts to.

The channel list is the one the rotation already uses (bot_kv
promo_daily_channels), so the announcement lands exactly where the bot's other
posts go and adding a channel needs no change here.

It resolves every handle first and prints the chat each post landed in, so the
result can be checked rather than assumed. The run is recorded in bot_kv, so a
second dispatch cannot post the same announcement twice.

Run by .github/workflows/contest-post.yml (dispatch only).
"""
import sys

import requests

import bot
import promo_rotation

CONTEST_KEY = "2026-12-21_2026-12-30"
MARKER = "contest_post:" + CONTEST_KEY

# Approved by the owner on 2026-12-20, verbatim. No point numbers in it.
CAPTION = ("🏆 مسابقة الإحالات — 10 أيام\n"
           "\n"
           "📅 من 21 لـ 30 ديسمبر\n"
           "🎯 اعمل دعوات في بوت إحالاتي، وكل صاحب دعوة بيعمل مهامه بيتحسب لك.\n"
           "🥇🥈🥉 المراكز التلاتة الأولى ليهم جوائز كبيرة.\n"
           "🎁 والباقي من اللي في الترتيب ليه مكافأة.\n"
           "📊 الترتيب النهائي بيتحسب آخر يوم المسابقة.\n"
           "ℹ️ الجوايز نقاط جوه البوت، مش كاش.\n"
           "👉 t.me/EhalatyaiBot")


def post_one(chat_id, text):
    response = requests.post(
        bot.API + "sendMessage",
        data={"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"},
        timeout=60,
    )
    data = response.json()
    print("telegram ok:", data.get("ok"), data.get("description") or "")
    if not data.get("ok"):
        return None
    result = data.get("result") or {}
    landed = result.get("chat") or {}
    print("  message_id:", result.get("message_id"))
    print("  landed in: id=%s type=%s title=%r username=@%s"
          % (landed.get("id"), landed.get("type"), landed.get("title"), landed.get("username")))
    return {"chat_id": landed.get("id"), "username": landed.get("username"),
            "message_id": result.get("message_id")}


def main():
    store = bot.store
    try:
        if store.kv_get(MARKER):
            print("already posted:", store.kv_get(MARKER))
            return 0
    except Exception as exc:
        print("could not read the marker (%s); refusing rather than posting twice" % exc)
        return 1

    targets = promo_rotation.channels(store)
    print("channels:", targets)
    if not targets:
        print("refusing: no channel to post to")
        return 1

    done = []
    failed = 0
    for target in targets:
        chat = bot.call("getChat", chat_id=target) or {}
        if not chat.get("id"):
            print("could not resolve %s: %s" % (target, chat))
            failed += 1
            continue
        print("channel: id=%s title=%r username=@%s"
              % (chat.get("id"), chat.get("title"), chat.get("username")))
        if target.startswith("@") and (chat.get("username") or "").lower() != target.lstrip("@").lower():
            print("refusing %s: that handle resolved to a different chat" % target)
            failed += 1
            continue
        landed = post_one(chat["id"], CAPTION)
        if not landed:
            failed += 1
            continue
        done.append(dict(landed, target=target))

    print("\nposted to %s of %s channels" % (len(done), len(targets)))
    for row in done:
        print("  %s -> message %s (@%s)" % (row["target"], row["message_id"], row["username"]))
    if done:
        try:
            store.kv_set(MARKER, {"at": bot.local_now().isoformat(), "posts": done})
        except Exception as exc:
            print("warning: the post went out but the marker could not be written: %s" % exc)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
