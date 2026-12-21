"""One-off, idempotent contest clarification post. Run only from a temporary branch."""
import requests
import bot

POST_ID = "contest-clarification-2026-12-21-v1"
TEXT = """📌 توضيح بخصوص المسابقة

الدعوة بتتحسب لما اللي دعيته يعمل أول مهمة وتاخد موافقة عليها قبل 30 ديسمبر 11:59 بالليل بتوقيت القاهرة.
بعد الميعاد ده الترتيب بيتقفل، وأي موافقة بعديه مش بتتحسب.
👉 t.me/EhalatyaiBot"""
TARGETS = [
    {"name": "Easy cash", "username": "Easycash26", "chat_id": "-1002081061708", "type": "channel"},
    {"name": "ᎷᏒ.ᎷᎾᎻᎪᎷᎬᎠ ᙭👌", "username": "Arabesque20", "chat_id": "-1004320157294", "type": "channel"},
    {"name": "المـطور يــاسين", "username": "SPR_YSN", "chat_id": "-1004371104188", "type": "channel"},
    {"name": "Ref Exchange | تبادل", "username": "V322441", "chat_id": "-1004441615534", "type": "group"},
    {"name": "Link Share Group", "username": "LinkShareGroup15", "chat_id": "-1003937571296", "type": "group"},
]


def main():
    store = bot.store
    me = bot.call("getMe") or {}
    if not me.get("id"):
        print("refusing: could not verify the bot identity")
        return 1

    failed = 0
    for target in TARGETS:
        chat_id = target["chat_id"]
        marker = f"{POST_ID}:{chat_id}"
        previous = store.kv_get(marker)
        if isinstance(previous, dict) and previous.get("state") == "sent":
            print(f"SKIP already posted: {target['username']}")
            continue
        if previous and not (isinstance(previous, dict) and previous.get("state") == "failed"):
            print(f"REVIEW uncertain prior attempt; refusing to duplicate: {target['username']}")
            failed += 1
            continue

        chat = bot.call("getChat", chat_id=chat_id) or {}
        username = (chat.get("username") or "").casefold()
        expected_username = target["username"].casefold()
        expected_types = ("channel",) if target["type"] == "channel" else ("group", "supergroup")
        if str(chat.get("id")) != chat_id or username != expected_username or chat.get("type") not in expected_types:
            print(f"REFUSED target mismatch for {target['username']}: id={chat.get('id')} type={chat.get('type')} username={chat.get('username')}")
            failed += 1
            continue

        member = bot.call("getChatMember", chat_id=chat_id, user_id=me["id"]) or {}
        if member.get("status") not in ("administrator", "creator"):
            print(f"REFUSED: bot lacks admin status in {target['username']}: {member.get('status')}")
            failed += 1
            continue
        if target["type"] == "channel" and member.get("can_post_messages") is not True:
            print(f"REFUSED: bot has no channel-post permission in {target['username']}")
            failed += 1
            continue

        store.kv_set(marker, {"state": "sending", "username": target["username"], "started_at": bot.local_now().isoformat()})
        try:
            response = requests.post(
                bot.API + "sendMessage",
                data={"chat_id": chat_id, "text": TEXT, "disable_web_page_preview": "true"},
                timeout=60,
            )
            body = response.json()
        except Exception as exc:
            print(f"RESULT UNCERTAIN for {target['username']}; marker retained to prevent duplicate: {type(exc).__name__}")
            failed += 1
            continue

        if not body.get("ok"):
            description = (body.get("description") or f"HTTP {response.status_code}")[:250]
            store.kv_set(marker, {"state": "failed", "username": target["username"], "error": description, "at": bot.local_now().isoformat()})
            print(f"FAILED {target['username']}: {description}")
            failed += 1
            continue

        result = body.get("result") or {}
        message_id = result.get("message_id")
        if not message_id:
            print(f"RESULT UNCERTAIN for {target['username']}; marker retained to prevent duplicate")
            failed += 1
            continue
        store.kv_set(marker, {"state": "sent", "username": target["username"], "message_id": message_id, "at": bot.local_now().isoformat()})
        print(f"POSTED {target['name']}: https://t.me/{target['username']}/{message_id}")

    print(f"Finished: {len(TARGETS) - failed} targets successful or already posted; {failed} unresolved")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
