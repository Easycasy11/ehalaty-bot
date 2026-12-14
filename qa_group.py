"""Group behaviour: the bot must be silent on ordinary group messages."""
import qa_flows as Q
import bot

bot.store = Q.FakeStore()
bot.limits = bot.store.limits()
bot.call = Q.fake_call
bot.gate_blocks = lambda *a, **k: False

RESULTS = []
GROUP = {"id": -1004441615534, "type": "supergroup", "title": "QA group"}
USER = {"id": 900009, "username": "qa", "first_name": "QA"}


def group_msg(text, entities=None, photo=False):
    before = len(Q.OUT)
    msg = {"chat": GROUP, "from": USER, "text": text, "message_id": 11}
    if entities:
        msg["entities"] = entities
    if photo:
        msg["photo"] = [{"file_id": "F1"}]
        msg.pop("text", None)
        msg["caption"] = ""
    bot.on_message(msg)
    return "\n".join(Q.OUT[before:])


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))


check("1 ordinary message -> no reply", group_msg("السلام عليكم") == "")
check("2 ordinary message with a link -> no reply", group_msg("https://t.me/somechannel") == "")
check("3 a photo -> no reply", group_msg("", photo=True) == "")
check("4 a bare number -> no reply", group_msg("1500") == "")
check("5 another bot command (/ban) -> no reply", group_msg("/ban") == "")
check("6 proof-looking text -> no reply", group_msg("انضميت باسم @qa") == "")

t = group_msg("/start")
check("7 /start in a group -> one short reply with a private button", "الخاص" in t and len(t) < 200, t[:120])
t = group_msg("/balance")
check("8 /balance in a group -> one short reply", "الخاص" in t and len(t) < 200, t[:120])
t = group_msg("@EhalatyaiBot ايه ده")
check("9 a mention -> one short reply", "الخاص" in t and len(t) < 200, t[:120])
t = group_msg("/start@EhalatyaiBot", entities=[{"type": "bot_command", "offset": 0, "length": 18}])
check("10 /start@bot in a group -> one short reply", "الخاص" in t and len(t) < 200, t[:120])
t = group_msg("hello @ehalatyaiBOT how", entities=[{"type": "mention", "offset": 6, "length": 13}])
check("11 case-insensitive mention -> one short reply", "الخاص" in t, t[:120])

# a callback that somehow arrives from a group must not render anything there
before = len(Q.OUT)
bot.on_callback({"id": "cb", "data": "list:channel:0", "from": USER,
                 "message": {"chat": GROUP, "message_id": 11}})
check("12 callback from a group -> nothing rendered", len(Q.OUT) == before, "")

# the private chat keeps working
PRIVATE = {"id": 900010, "type": "private"}
before = len(Q.OUT)
bot.on_message({"chat": PRIVATE, "from": {"id": 900010, "username": "p", "first_name": "P"}, "text": "/start"})
t = "\n".join(Q.OUT[before:])
check("13 private chat still gets the language picker", "اختار اللغة" in t, t[:100])

print("=== GROUP CHECKS ===")
fails = 0
for name, ok, detail in RESULTS:
    print(("PASS  " if ok else "FAIL  ") + name + (("  | " + detail) if detail and not ok else ""))
    if not ok:
        fails += 1
print("\n%d checks, %d failed" % (len(RESULTS), fails))
