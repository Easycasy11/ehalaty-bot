"""Read-only health check for the deployed bot: prints what the live database and
Telegram actually answer, so a deploy can be verified without touching the poller.

Run by .github/workflows/smoke.yml. It never sends a message to a member and never
polls getUpdates (the running worker owns that).
"""
import os

import bot


def line(title, value):
    print("%-42s %s" % (title + ":", value))


def main():
    line("bot token present", bool(os.environ.get("TELEGRAM_BOT_TOKEN")))
    line("database url present", bool(os.environ.get("DATABASE_URL")))

    me = bot.call("getMe") or {}
    line("getMe", "@%s (id %s)" % (me.get("username"), me.get("id")))
    line("reads all group messages", me.get("can_read_all_group_messages"))
    bot.BOT_ID["value"] = me.get("id")

    for handle in ("@Easycash26", "@mohammedmony0", "@LinkShareGroup15", "-1004418581567"):
        member = bot.call("getChatMember", chat_id=handle, user_id=me.get("id"))
        if not member:
            line("getChatMember " + handle, "no answer (bot not a member, or not an admin)")
            continue
        rights = {k: member.get(k) for k in ("can_post_messages", "can_delete_messages",
                                             "can_pin_messages", "can_restrict_members")
                  if k in member}
        line("getChatMember " + handle, "%s %s" % (member.get("status"), rights))

    # the gate the bot actually runs with, straight from app_settings
    bot.GATE["loaded_at"] = 0
    line("gate channels", bot.gate_config())
    for key in ("gate_enabled", "contest_enabled", "contest_bonus_1", "contest_bonus_2",
                "contest_bonus_3", "contest_weekday", "reminders_enabled"):
        try:
            line("setting " + key, bot.store.setting(key))
        except Exception as exc:
            line("setting " + key, "FAILED: %s" % exc)

    for table in ("bot_kv", "bot_reminders", "bot_group_settings"):
        try:
            rows = bot.store._all("select count(*) as n from public.%s" % table)
            line("table " + table, "ok, %s row(s)" % rows[0]["n"])
        except Exception as exc:
            line("table " + table, "FAILED: %s" % exc)

    try:
        top = bot.store.week_earners(bot.local_now().replace(hour=0, minute=0, second=0),
                                     bot.local_now(), limit=3)
        line("week_earners function", "ok, %s row(s)" % len(top))
    except Exception as exc:
        line("week_earners function", "FAILED: %s" % exc)

    line("reminders due now", bot.reminder_sweep())
    line("weekly contest sweep", bot.contest_sweep())
    line("kv keys", [r["key"] for r in bot.store._all("select key from public.bot_kv order by key")])


if __name__ == "__main__":
    main()
