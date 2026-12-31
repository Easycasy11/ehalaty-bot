"""Write site/app/i18n.json from the app's own table.

The app speaks the bot's three languages: Arabic as written in app.js, and the
English and Russian of site_i18n_src.py. The words are the bot's words — points,
ad, task, reward, proof, claim, balance, referral link — so a member reads the
same thing in the bot and in the app.

Run by .github/workflows/site-deploy.yml before publishing, by tests.yml as a
check (--check refuses a stale or incomplete file), and by hand:

    python3 site_i18n.py
    python3 site_i18n.py --check
"""
import json
import os
import re
import sys

from site_i18n_src import EN, RU, PATTERNS

OUT = os.path.join("site", "app", "i18n.json")

# Nothing in the app may promise money, profit or a guaranteed result. These are
# the words that would: the check below refuses a translation carrying them.
BANNED = (
    "profit", "earn money", "guarantee", "guaranteed", "income", "passive",
    "прибыль", "заработок", "гарант", "доход",
)


def build():
    for key in EN:
        if key not in RU:
            raise SystemExit("missing Russian for: %r" % key)
    for key in RU:
        if key not in EN:
            raise SystemExit("missing English for: %r" % key)
    for lang, table in (("en", EN), ("ru", RU)):
        for key, value in table.items():
            low = value.lower()
            for word in BANNED:
                if word in low:
                    raise SystemExit("%s translation of %r carries %r" % (lang, key, word))
    def js(pair):
        # JavaScript replaces with $1; the table is written Python-style so it
        # reads like re.sub. Convert here, in one place.
        repl = pair[1]
        for n in range(1, 10):
            repl = repl.replace("\\" + str(n), "$" + str(n))
        return [pair[0], repl]

    data = {
        "en": dict(sorted(EN.items())),
        "ru": dict(sorted(RU.items())),
        "patterns": {
            "en": [js(p) for p in PATTERNS["en"]],
            "ru": [js(p) for p in PATTERNS["ru"]],
        },
    }
    return data


def main():
    check = "--check" in sys.argv[1:]
    data = build()
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=False)
    if check:
        current = ""
        if os.path.exists(OUT):
            with open(OUT, encoding="utf-8") as fh:
                current = fh.read()
        if current != text:
            raise SystemExit("%s is stale: run python3 site_i18n.py" % OUT)
        print("i18n.json is current: %d strings in en, %d in ru, %d patterns each"
              % (len(data["en"]), len(data["ru"]), len(data["patterns"]["en"])))
        return
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("wrote %s: %d strings in en, %d in ru, %d patterns each (%d bytes)"
          % (OUT, len(data["en"]), len(data["ru"]), len(data["patterns"]["en"]),
             os.path.getsize(OUT)))


if __name__ == "__main__":
    main()
