"""Change one app setting, for the owner's own configuration.

Settings live in app_settings and the bot reads them without a deploy, so this
is how a channel list or a switch is changed on purpose instead of editing code.
Run by .github/workflows/set-setting.yml (dispatch only):

    KEY=gate_channels TEXT='@Easycash26,@mohammedmony0' python3 set_setting.py
    KEY=gate_enabled VALUE=1 python3 set_setting.py

It prints the old and the new value so the log shows exactly what changed.
"""
import os
import sys

import bot

ALLOWED = {
    "gate_channels", "gate_channel", "gate_enabled",
    "autopost_enabled", "autopost_channel", "nudge_enabled",
    "referral_bonus", "referral_cap", "starter_points", "publish_cost",
    "react_chats",
    "contest_enabled", "contest_weekday",
    "contest_bonus_1", "contest_bonus_2", "contest_bonus_3",
}


def main():
    key = (os.environ.get("KEY") or "").strip()
    text = os.environ.get("TEXT")
    value = os.environ.get("VALUE")
    if key not in ALLOWED:
        print("refused: %r is not in the allowed list %s" % (key, sorted(ALLOWED)))
        return 1
    if text is None and value is None:
        print("nothing to set: pass TEXT or VALUE")
        return 1
    old = bot.store.setting_text(key)
    old_value = bot.store.setting(key)
    if text is not None:
        bot.store._exec(
            "insert into public.app_settings (key, value, text_value) values (%s, 0, %s)"
            " on conflict (key) do update set text_value = excluded.text_value",
            (key, text))
    else:
        bot.store._exec(
            "insert into public.app_settings (key, value, text_value) values (%s, %s, null)"
            " on conflict (key) do update set value = excluded.value",
            (key, int(value)))
    print("key:", key)
    print("before:", repr(old), "value:", repr(old_value))
    print("after :", repr(bot.store.setting_text(key)), "value:", repr(bot.store.setting(key)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
