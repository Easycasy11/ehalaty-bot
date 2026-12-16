"""Drives the real bot handlers in Arabic, English and Russian and records every
text the bot would send, so the three languages can be checked side by side.

Run: python3 i18n_flows.py            -> prints a table per screen
     python3 i18n_flows.py --all      -> prints every captured message
"""
import sys

import qa_flows as Q
import bot

LANGUAGE = {}


class LangStore(Q.FakeStore):
    def profile(self, user_id):
        row = super().profile(user_id)
        if row:
            row = dict(row)
            row["language"] = LANGUAGE.get(user_id)
        return row

    def linked_profile(self, tg_id):
        uid = "u%s" % tg_id
        return self.profile(uid) if uid in Q.POINTS else None

    def set_language(self, user_id, lang):
        LANGUAGE[user_id] = lang


bot.store = LangStore()
bot.limits = bot.store.limits()
bot.call = Q.fake_call
bot.send_photo = lambda chat_id, file_id, caption, keyboard=None: Q.fake_call("sendPhoto", text=caption)
bot.gate_blocks = lambda *a, **k: False

STEPS = []


def capture(label, fn):
    before = len(Q.OUT)
    result = fn()
    STEPS.append((label, "\n".join(Q.OUT[before:]), result))
    return result


def run_lang(code, owner_id, member_id):
    LANGUAGE.clear()
    bot.SESSIONS.clear()
    Q.POINTS.clear()
    Q.POINTS["u%d" % owner_id] = 20000
    Q.LISTINGS.clear()
    Q.CLAIMS.clear()
    owner = {"id": owner_id, "username": "o%s" % code, "first_name": "O"}
    member = {"id": member_id, "username": "m%s" % code, "first_name": "M"}

    capture("[%s] 1. first /start -> language picker" % code,
            lambda: Q.msg("/start", owner))
    capture("[%s] 2. choose the language -> saved" % code,
            lambda: Q.cb("lang:%s" % code, owner))
    capture("[%s] 3. sections" % code, lambda: Q.cb("list:channel:0", owner))
    capture("[%s] 4. publish intro" % code, lambda: Q.cb("new", owner))
    capture("[%s] 5. choose type" % code, lambda: Q.cb("kind:channel", owner))
    for line in ["QA %s channel" % code, "https://t.me/qa%s" % code, "Join and wait", "1000"]:
        capture("[%s] 6. publish step -> %s" % (code, line[:12]), lambda line=line: Q.msg(line, owner))
    capture("[%s] 7. slots step" % code, lambda: Q.msg("10", owner))

    # the member takes the task, in their own language
    capture("[%s] 8. member first /start" % code, lambda: Q.msg("/start", member))
    capture("[%s] 9. member chooses their language" % code, lambda: Q.cb("lang:%s" % code, member))
    listing_id = [row for row in Q.LISTINGS if row["owner_id"] == "u%d" % owner_id][-1]["id"]
    capture("[%s] 10. member opens the card" % code,
            lambda: Q.cb("card:%s" % listing_id, member))
    capture("[%s] 11. member taps the claim button" % code,
            lambda: Q.cb("claim:%s" % listing_id, member))
    capture("[%s] 12. member sends proof" % code,
            lambda: Q.msg("https://t.me/qa%s joined as @m%s" % (code, code), member))
    capture("[%s] 13. owner inbox" % code, lambda: Q.cb("inbox", owner))
    claim_id = [k for k, c in Q.CLAIMS.items() if c["claimant_id"] == "u%d" % member_id][0]
    capture("[%s] 14. owner approves" % code, lambda: Q.cb("rvok:%s" % claim_id, owner))
    capture("[%s] 15. member balance" % code, lambda: Q.cb("balance", member))


run_lang("ar", 910001, 910002)
run_lang("en", 920001, 920002)
run_lang("ru", 930001, 930002)

if "--all" in sys.argv:
    for label, text, _ in STEPS:
        print("=" * 70)
        print(label)
        print("-" * 70)
        print(text)
    raise SystemExit(0)

# one block per screen, the three languages under each other
labels = []
for label, _, _ in STEPS:
    key = label.split("] ", 1)[1]
    if key not in labels:
        labels.append(key)
by_lang = {}
for label, text, _ in STEPS:
    code, key = label[1:3], label.split("] ", 1)[1]
    by_lang.setdefault(key, {})[code] = text

for key in labels:
    print("=" * 78)
    print(key)
    for code in ("ar", "en", "ru"):
        text = by_lang.get(key, {}).get(code, "")
        print("-" * 78)
        print("[%s] %s" % (code, text.replace("\n", "\n    ")))

# ---------------------------------------------------------------- plural forms
import i18n as _i18n

CHECKS = []


def plural_check(lang, template, expected):
    _i18n.set_lang(lang)
    got = _i18n.localise(template)
    CHECKS.append((lang, template, got, expected, got == expected))


plural_check("ru", "Баланс: %s баллов" % 1, "Баланс: 1 балл")
plural_check("ru", "Баланс: %s баллов" % 3, "Баланс: 3 балла")
plural_check("ru", "Баланс: %s баллов" % 5, "Баланс: 5 баллов")
plural_check("ru", "Баланс: %s баллов" % 11, "Баланс: 11 баллов")
plural_check("ru", "Баланс: %s баллов" % 21, "Баланс: 21 балл")
plural_check("ru", "Осталось %s мест" % 2, "Осталось 2 места")
plural_check("ru", "Осталось %s мест" % 5, "Осталось 5 мест")
plural_check("en", "Balance: %s points" % 1, "Balance: 1 point")
plural_check("en", "Balance: %s points" % 2, "Balance: 2 points")

fails = [c for c in CHECKS if not c[4]]
print("\n=== PLURAL CHECKS ===")
for lang, template, got, expected, ok in CHECKS:
    print(("PASS  " if ok else "FAIL  ") + "%s | %s -> %s" % (lang, template, got))
print("%d plural checks, %d failed" % (len(CHECKS), len(fails)))
