"""Add the member-facing AI answer and the AI translation fallback, both switched off."""
p = 'bot.py'
s = open(p, encoding='utf-8').read()

anchor = 'def ai_when_text(value):'
block = '''AI_REPLY_MINUTE = 10
AI_REPLY_HOUR = 120
AI_REPLY_PER_MEMBER_HOUR = 10
AI_REPLY_MAX_CHARS = 900
AI_USAGE = {"minute": [], "hour": [], "members": {}}
AI_PROMPT = (
    "\\u0627\\u0646\\u062a \\u0645\\u0633\\u0627\\u0639\\u062f \\u0628\\u0648\\u062a \\u0625\\u062d\\u0627\\u0644\\u0627\\u062a\\u064a "
    "(\\u0628\\u0648\\u062a \\u062a\\u0628\\u0627\\u062f\\u0644 \\u0625\\u062d\\u0627\\u0644\\u0627\\u062a \\u0648\\u0646\\u0642\\u0627\\u0637). "
    "\\u062c\\u0627\\u0648\\u0628 \\u0628\\u0627\\u062e\\u062a\\u0635\\u0627\\u0631 \\u062c\\u062f\\u0627 (\\u062a\\u0644\\u0627\\u062a \\u0633\\u0637\\u0648\\u0631 \\u0643\\u062d\\u062f \\u0623\\u0642\\u0635\\u0649) "
    "\\u0648\\u0628\\u0646\\u0641\\u0633 \\u0644\\u063a\\u0629 \\u0627\\u0644\\u0633\\u0624\\u0627\\u0644 (\\u0639\\u0631\\u0628\\u064a\\u060c \\u0625\\u0646\\u062c\\u0644\\u064a\\u0632\\u064a\\u060c \\u0631\\u0648\\u0633\\u064a). "
    "\\u0645\\u0645\\u0646\\u0648\\u0639 \\u062a\\u0642\\u0648\\u0644 \\u0623\\u0631\\u0642\\u0627\\u0645 \\u0645\\u0646 \\u0639\\u0646\\u062f\\u0643 \\u0639\\u0646 \\u0627\\u0644\\u0646\\u0642\\u0627\\u0637 \\u0623\\u0648 \\u0627\\u0644\\u0623\\u0633\\u0639\\u0627\\u0631. "
    "\\u0645\\u0645\\u0646\\u0648\\u0639 \\u062a\\u0648\\u0639\\u062f \\u0628\\u0623\\u064a \\u062d\\u0627\\u062c\\u0629 \\u0645\\u0627\\u0644\\u064a\\u0629 \\u0623\\u0648 \\u062a\\u0642\\u0631\\u0631 \\u0641\\u064a \\u0634\\u0643\\u0648\\u0649. "
    "\\u0644\\u0648 \\u0645\\u0639\\u0631\\u0641\\u062a\\u0634\\u060c \\u0642\\u0648\\u0644 \\u0625\\u0646 \\u0627\\u0644\\u0645\\u0633\\u0624\\u0648\\u0644 \\u0647\\u064a\\u0631\\u062f.\\n\\n"
    "\\u0627\\u0644\\u0633\\u0624\\u0627\\u0644: %s")

AI_OWNER_WORDS = (
    "\\u0641\\u0644\\u0648\\u0633", "\\u0646\\u0642\\u0637", "\\u0633\\u062d\\u0628", "\\u0625\\u062b\\u0628\\u0627\\u062a",
    "\\u0627\\u062b\\u0628\\u0627\\u062a", "\\u0634\\u0643\\u0648\\u0649", "\\u0634\\u0643\\u0648\\u0629",
    "\\u0645\\u0634\\u0643\\u0644\\u0629", "\\u062f\\u0641\\u0639", "\\u0627\\u0633\\u062a\\u0631\\u062c\\u0627\\u0639",
    "\\u0631\\u0635\\u064a\\u062f", "\\u0645\\u0637\\u0627\\u0644\\u0628\\u0629", "\\u0646\\u062c\\u0648\\u0645",
    "money", "points", "withdraw", "refund", "proof", "complaint", "problem",
    "payment", "paid", "charge", "stars", "balance",
    "\\u0434\\u0435\\u043d\\u044c\\u0433\\u0438", "\\u0431\\u0430\\u043b\\u043b\\u044b", "\\u0432\\u044b\\u0432\\u043e\\u0434",
    "\\u0434\\u043e\\u043a\\u0430\\u0437\\u0430\\u0442\\u0435\\u043b\\u044c\\u0441\\u0442\\u0432\\u043e",
    "\\u0436\\u0430\\u043b\\u043e\\u0431\\u0430", "\\u043e\\u043f\\u043b\\u0430\\u0442\\u0430",
    "\\u0432\\u043e\\u0437\\u0432\\u0440\\u0430\\u0442", "\\u043f\\u0440\\u043e\\u0431\\u043b\\u0435\\u043c\\u0430",
)


def ai_needs_owner(text):
    """True when the message is about money, points, proofs or a complaint."""
    low = (text or "").lower()
    return any(word in low for word in AI_OWNER_WORDS)


def ai_take_token(member_id):
    """A per-minute, per-hour and per-member cap. False when the member waits."""
    now = time.time()
    AI_USAGE["minute"] = [t for t in AI_USAGE["minute"] if now - t < 60]
    AI_USAGE["hour"] = [t for t in AI_USAGE["hour"] if now - t < 3600]
    mine = [t for t in AI_USAGE["members"].get(member_id, []) if now - t < 3600]
    if (len(AI_USAGE["minute"]) >= AI_REPLY_MINUTE or len(AI_USAGE["hour"]) >= AI_REPLY_HOUR
            or len(mine) >= AI_REPLY_PER_MEMBER_HOUR):
        AI_USAGE["members"][member_id] = mine
        return False
    AI_USAGE["minute"].append(now)
    AI_USAGE["hour"].append(now)
    mine.append(now)
    AI_USAGE["members"][member_id] = mine
    return True


def tell_owner(chat_id, tg_user, text):
    """A question the model must not answer goes to the owner as a plain message."""
    try:
        ids = store.admin_telegram_ids() or []
    except Exception as exc:
        log.warning("ai: no owner to tell: %s", exc)
        return False
    if not ids:
        return False
    who = html.escape(str(tg_user.get("first_name") or tg_user.get("username") or chat_id))
    body = tr("\\U0001f4e9 <b>\\u0631\\u0633\\u0627\\u0644\\u0629 \\u0645\\u062d\\u062a\\u0627\\u062c\\u0629 "
              "\\u062a\\u062f\\u062e\\u0644\\u0643</b>\\n\\n\\u0645\\u0646: %s (<code>%s</code>)\\n\\n%s") % (
        who, chat_id, html.escape((text or "")[:500]))
    for admin_id in ids:
        send(admin_id, body)
    return True


def ai_answer(chat_id, tg_user, text):
    """A short automatic answer to a plain question.

    Returns True when the bot answered, or handed the question to the owner, so the
    caller stops. Money, points, proofs and complaints are never answered here: they
    go to the owner. When the key is missing or its quota is spent, this returns
    False and the member gets the bot's ordinary reply.
    """
    if not growth_on("ai_replies_enabled"):
        return False
    if ai_needs_owner(text):
        if tell_owner(chat_id, tg_user, text):
            send(chat_id, tr("\\U0001f4e8 \\u0648\\u0635\\u0644\\u062a\\u0646\\u064a\\u060c "
                             "\\u0648\\u0628\\u0644\\u0651\\u063a\\u062a \\u0627\\u0644\\u0645\\u0633\\u0624\\u0648\\u0644 "
                             "\\u0648\\u0647\\u064a\\u0631\\u062f \\u0639\\u0644\\u064a\\u0643."),
                 [[{"text": tr("\\U0001f3e0 \\u0627\\u0644\\u0642\\u0627\\u0626\\u0645\\u0629"),
                    "callback_data": "menu"}]])
            return True
        return False
    if not ai_ready() or not ai_take_token(tg_user.get("id")):
        return False
    answer = ai_call(AI_PROMPT % (text or "")[:400])
    if not answer:
        return False
    send(chat_id, tr("\\U0001f916 <b>\\u0631\\u062f \\u0622\\u0644\\u064a</b>\\n\\n%s")
         % html.escape(answer[:AI_REPLY_MAX_CHARS]),
         [[{"text": tr("\\U0001f3e0 \\u0627\\u0644\\u0642\\u0627\\u0626\\u0645\\u0629"), "callback_data": "menu"}]])
    return True


'''
assert anchor in s, 'ai anchor'
s = s.replace(anchor, block + anchor, 1)

# the free-text fallback: try the model first, then the ordinary menu line
old = '''        send(chat_id, tr("مش فاهم الرسالة دي 🤔'''
assert old in s, 'fallback anchor'
s = s.replace(old, '''        if ai_answer(chat_id, tg_user, text):
            return
        send(chat_id, tr("مش فاهم الرسالة دي 🤔''', 1)

# translation: MyMemory first, the model as the fallback
old_tr = '''    try:
        out = mymemory_translate(phrase, source, target)
    except TranslateLimit as exc:'''
new_tr = '''    try:
        out, via = translate_phrase(phrase, source, target)
    except TranslateLimit as exc:'''
assert old_tr in s, 'translate anchor'
s = s.replace(old_tr, new_tr, 1)

old_tail = '''    send_translation(chat_id, phrase, out)'''
assert old_tail in s, 'translate tail anchor'
s = s.replace(old_tail, '''    send_translation(chat_id, phrase, out, via)''', 1)

old_send = '''def send_translation(chat_id, phrase, out):'''
assert old_send in s, 'send_translation anchor'
new_send = '''def translate_phrase(phrase, source, target):
    """MyMemory first (free), then the owner's key when it is available."""
    try:
        return mymemory_translate(phrase, source, target), "mymemory"
    except TranslateLimit:
        raise
    except Exception as exc:
        log.warning("translate: the free provider failed: %s", exc)
        out = ai_translate(phrase, target)
        if not out:
            raise
        return out, "ai"


def ai_translate(phrase, target):
    """A translation from the owner's key, or None. Never raises."""
    if not growth_on("ai_translate_enabled") or not ai_ready():
        return None
    names = {"ar": "Arabic", "en": "English", "ru": "Russian"}
    prompt = ("Translate the text into %s. Answer with the translation only, no notes.\\n\\n%s"
              % (names.get(target, target), phrase))
    return ai_call(prompt, timeout=25)


def send_translation(chat_id, phrase, out, via="mymemory"):'''
s = s.replace(old_send, new_send, 1)

# the footer names where the translation came from
old_footer = '''"من MyMemory — مجاني.") % ('''
assert old_footer in s, 'footer anchor'
new_footer = '''%s) % ('''
s = s.replace(old_footer, new_footer, 1)
old_call = '''             html.escape(out), html.escape(phrase)),'''
assert old_call in s, 'footer call anchor'
new_call = '''             html.escape(out), html.escape(phrase),
             tr("من MyMemory — مجاني.") if via == "mymemory" else tr("ترجمة آلية.")),'''
s = s.replace(old_call, new_call, 1)

open(p, 'w', encoding='utf-8').write(s)
print('features added')
