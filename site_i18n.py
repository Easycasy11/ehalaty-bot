"""Build site/app/i18n.json from the bot's own translation tables.

The app speaks the bot's three languages, and the words are the bot's words: this
script takes the app's own strings, looks each one up in tr_en.py / tr_ru.py, and
writes only the ones the bot already translates. A string the bot does not
translate stays Arabic in the app, which is exactly the rule: no new translation
invented for the app.

Run by .github/workflows/site-deploy.yml before publishing, and by hand:

    python3 site_i18n.py
"""
import json
import os
import re
import sys

from tr_en import EN
from tr_ru import RU

APP_DIR = os.path.join("site", "app")
FILES = ["app.js", "index.html"]
OUT = os.path.join(APP_DIR, "i18n.json")

# Arabic strings the app can show, taken from the files themselves: a JS string
# literal or an HTML text/attribute value that carries Arabic letters.
ARABIC = re.compile(r"[\u0600-\u06FF]")
LITERAL = re.compile(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|>([^<>]+)<')


def strings_in(path):
    found = set()
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    for m in LITERAL.finditer(text):
        raw = m.group(1) or m.group(2) or m.group(3) or ""
        raw = raw.strip()
        if raw and ARABIC.search(raw):
            found.add(raw)
    return found


def main():
    wanted = set()
    for name in FILES:
        path = os.path.join(APP_DIR, name)
        if os.path.exists(path):
            wanted |= strings_in(path)
    table = {}
    for lang, source in (("en", EN), ("ru", RU)):
        picked = {key: source[key] for key in wanted if key in source}
        if picked:
            table[lang] = picked
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(table, fh, ensure_ascii=False, separators=(",", ":"))
    size = os.path.getsize(OUT)
    print("app strings with Arabic: %d" % len(wanted))
    for lang in ("en", "ru"):
        print("  %s: %d translated by the bot" % (lang, len(table.get(lang, {}))))
    print("wrote %s (%d bytes)" % (OUT, size))
    if size > 60000:
        print("::warning::i18n.json is large; check that the app is not carrying the whole table")
    return 0


if __name__ == "__main__":
    sys.exit(main())
