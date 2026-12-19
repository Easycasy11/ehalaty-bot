"""One post a day, rotating through the approved posts.

It reads the rotation index from app_settings, sends the next post (image +
caption exactly as approved) to the channel named by app_settings
promo_daily_channel, then moves the index on. Nothing here starts on its own:
the workflow has no cron until Mohamed confirms, and a dispatch is the only way
to run it.

    promo_rotation_index    which post is next (0, 1, 2, ...)
    promo_daily_channel     the chat the daily post goes to (default @Easycash26)
"""
import sys

import requests

import bot

POSTS = [
    ("assets/promo/ehalaty-post-1.png",
     "🤖 إيه هو بوت إحالاتي؟\n"
     "🔄 سوق مهام وتبادل على تليجرام: انت تنشر مهمتك، وناس تدخل بوتك أو قناتك أو جروبك.\n"
     "🎯 وانت كمان تعمل مهام غيرك وتاخد نقاط على كل مهمة.\n"
     "📊 الإعلان والإثبات والرصيد كلهم في مكان واحد.\n"
     "💡 النقاط بتتصرف على إعلاناتك جوه البوت.\n"
     "👉 t.me/EhalatyaiBot"),
    ("assets/promo/ehalaty-post-2.png",
     "💰 إزاي تكسب نقاط وتستخدمها؟\n"
     "1️⃣ افتح البوت وشوف المهام المتاحة.\n"
     "2️⃣ اختار مهمة، وادخل البوت أو القناة أو الجروب المطلوب.\n"
     "3️⃣ البوت بيتأكد من المهمة، والنقاط بتتحول لرصيدك.\n"
     "✅ المكافأة من 1000 نقطة لكل مهمة.\n"
     "📢 رصيدك بيتصرف على إعلانك: أقل إعلان 10 أشخاص بـ10,010 نقطة.\n"
     "👉 t.me/EhalatyaiBot"),
    ("assets/promo/ehalaty-post-3.png",
     "🎁 1000 نقطة لكل دعوة\n"
     "بتتحسب بعد أول مهمة لللي بتدعوه، وكل ما تدعي ناس جادة رصيدك يزيد.\n"
     "👉 t.me/EhalatyaiBot"),
]


CHANNEL = "@Easycash26"   # the only channel Mohamed has cleared for the rotation


def main():
    store = bot.store
    index = int(store.setting("promo_rotation_index", 0) or 0)
    channel = CHANNEL
    image, caption = POSTS[index % len(POSTS)]

    chat = bot.call("getChat", chat_id=channel) or {}
    if not chat.get("id"):
        print("could not resolve %s: %s" % (channel, chat))
        return 1
    print("channel: id=%s title=%r username=@%s" % (chat.get("id"), chat.get("title"), chat.get("username")))
    print("rotation index: %s -> post %s (%s)" % (index, (index % len(POSTS)) + 1, image))

    with open(image, "rb") as handle:
        response = requests.post(
            bot.API + "sendPhoto",
            data={"chat_id": chat["id"], "caption": caption},
            files={"photo": handle},
            timeout=120,
        )
    data = response.json()
    print("telegram ok:", data.get("ok"), data.get("description") or "")
    if not data.get("ok"):
        return 1
    result = data.get("result") or {}
    landed = result.get("chat") or {}
    print("message_id:", result.get("message_id"))
    print("landed in: id=%s title=%r username=@%s"
          % (landed.get("id"), landed.get("title"), landed.get("username")))

    store._exec("insert into public.app_settings (key, value) values ('promo_rotation_index', %s)"
                " on conflict (key) do update set value = excluded.value", (index + 1,))
    print("next index:", index + 1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
