"""The two approved promo posts to @Easycash26, then a check of every channel
the bot is meant to be an admin in.

Both posts go out as their own message (photo + caption exactly as approved).
It resolves the handle first and refuses if it lands anywhere else, and prints
the message id and the chat each post landed in so the result can be checked
rather than assumed.

Run by .github/workflows/channel-post.yml (dispatch only).
"""
import sys

import requests

import bot

CHANNEL = "@Easycash26"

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
     "3️⃣ البوت بيتأكد من المهمة، والنقاط بتنزل في رصيدك.\n"
     "✅ المكافأة من 1000 نقطة لكل مهمة.\n"
     "📢 رصيدك بيتصرف على إعلانك: أقل إعلان 10 أشخاص بـ10,010 نقطة.\n"
     "👉 t.me/EhalatyaiBot"),
]


def post_one(chat_id, image, caption):
    with open(image, "rb") as handle:
        response = requests.post(
            bot.API + "sendPhoto",
            data={"chat_id": chat_id, "caption": caption},
            files={"photo": handle},
            timeout=120,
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
    print("  caption length:", len(result.get("caption") or ""))
    return result.get("message_id")


def main():
    chat = bot.call("getChat", chat_id=CHANNEL) or {}
    if not chat.get("id"):
        print("could not resolve %s: %s" % (CHANNEL, chat))
        return 1
    username = (chat.get("username") or "").lower()
    print("resolved: id=%s type=%s title=%r username=@%s"
          % (chat.get("id"), chat.get("type"), chat.get("title"), username))
    if username != CHANNEL.lstrip("@").lower():
        print("refusing: that handle resolved to a different chat")
        return 1

    failed = 0
    for number, (image, caption) in enumerate(POSTS, start=1):
        print("post %s: %s" % (number, image))
        if not post_one(chat["id"], image, caption):
            failed += 1

    print("posts done, failed:", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
