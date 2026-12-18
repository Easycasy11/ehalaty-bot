"""Fix the AI base: rename the colliding helper and rewrite the AI tests."""
import re

# ---- bot.py: when_text already exists later in the file, so the AI one gets its own name
p = 'bot.py'
s = open(p, encoding='utf-8').read()
old = 'def when_text(value):\n    """A date for a person, or a dash when it is missing."""'
new = 'def ai_when_text(value):\n    """A date for a person, or a dash when it is missing."""'
assert old in s
s = s.replace(old, new, 1)
assert s.count('ai_when_text(row.get("updated_at"))') == 1
assert 'when_text(row.get("last_ok_at"))' in s
s = s.replace('when_text(row.get("last_ok_at"))', 'ai_when_text(row.get("last_ok_at"))', 1)
open(p, 'w', encoding='utf-8').write(s)
print('bot.py fixed')

# ---- test_extras.py: replace the AI test block
p = 'test_extras.py'
s = open(p, encoding='utf-8').read()
start = s.index('# ---------------------------------------------------------------- the owner\'s AI key')
end = s.index('failed = [name for name, ok in CHECKS if not ok]')
block = '''# ---------------------------------------------------------------- the owner's AI key
SECRET_KEY = "AIzaSyTESTKEY0123456789abcdefghij"


class AiResp:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload or {}

    def json(self):
        return self._payload


class AiRequests:
    RequestException = Exception

    def __init__(self, status=200, payload=None):
        self.status = status
        self.payload = payload
        self.calls = 0

    def post(self, url, **kwargs):
        self.calls += 1
        return AiResp(self.status, self.payload)


def with_call_log(fn):
    """Run fn while bot.call only records the method names it was given."""
    seen = []
    real_call = bot.call
    bot.call = lambda method, **payload: seen.append(method) or None
    try:
        fn()
    finally:
        bot.call = real_call
    return seen


real_requests = bot.requests
AI_KEY.update({"value": None, "provider": None, "ok_at": None, "error": None})
bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})

start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"}, "from": MEMBER, "message_id": 90,
                "text": "/setai " + SECRET_KEY})
refused = "\\n".join(texts(start))
check("24a a member cannot set the AI key",
      AI_KEY["value"] is None and SECRET_KEY not in refused and refused.strip() != "",
      (AI_KEY["value"], refused[:60]))

start = len(OUT)
seen = with_call_log(lambda: bot.on_message(
    {"chat": {"id": 555002, "type": "private"}, "from": OWNER, "message_id": 91,
     "text": "/setai " + SECRET_KEY}))
stored_reply = "\\n".join(texts(start))
check("24b the owner's key is stored and never echoed back",
      AI_KEY["value"] == SECRET_KEY and SECRET_KEY not in stored_reply
      and AI_KEY["provider"] == "google", (AI_KEY["provider"], stored_reply[:80]))
check("24c the message that carried the key is deleted from the chat",
      "deleteMessage" in seen, seen)
source = open("bot.py", encoding="utf-8").read()
check("24d the log line is redacted for /setai",
      'shown = "<redacted>" if text.lower().startswith("/setai")' in source, "")

start = len(OUT)
bot.on_message({"chat": {"id": 555002, "type": "private"}, "from": OWNER, "text": "/aistatus"})
status = "\\n".join(texts(start))
check("24e /aistatus reports the key without showing it",
      SECRET_KEY not in status and "google" in status and "%" not in status, status[:200])

start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"}, "from": MEMBER, "text": "/aistatus"})
member_status = "\\n".join(texts(start))
check("24f /aistatus is admin only",
      SECRET_KEY not in member_status and "google" not in member_status, member_status[:80])

quota = AiRequests(status=429)
bot.requests = quota
bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})
check("24g a quota answer pauses the calls and returns nothing",
      bot.ai_call("hello") is None and bot.ai_cooling_down() and quota.calls == 1,
      (quota.calls, bot.AI_STATE["cooldown_until"]))
check("24h while paused the bot does not call the provider at all",
      bot.ai_call("again") is None and quota.calls == 1, quota.calls)
check("24i the pause is visible in /aistatus", "\\u0648\\u0627\\u0642\\u0641" in bot.ai_status_text(),
      bot.ai_status_text()[:160])

good = AiRequests(status=200, payload={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
bot.requests = good
bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})
check("24j a good answer comes back as text and marks the key as working",
      bot.ai_call("hello") == "ok" and AI_KEY["ok_at"], AI_KEY)

bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})
bot.requests = AiRequests(status=500)
check("24k a broken provider returns nothing instead of raising",
      bot.ai_call("hello") is None and AI_KEY["error"] == "http 500", AI_KEY["error"])
bot.requests = real_requests

check("24l the key table is locked down and in the migrations",
      "enable row level security" in open("sql/bot_ai.sql", encoding="utf-8").read()
      and "sql/bot_ai.sql" in open(".github/workflows/migrate.yml", encoding="utf-8").read(), "")

'''
s = s[:start] + block + s[end:]
open(p, 'w', encoding='utf-8').write(s)
print('tests rewritten')
