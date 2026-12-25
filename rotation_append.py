"""Add posts to the end of the channel rotation, without touching any entry.

The rotation list (repost_rotation_list) is read and written in one transaction
together with repost_rotation_index, so the running poller can never see a list
and an index from two different moments. Nothing is removed and nothing is
reordered: the new ids are appended in the order given, and the index keeps
pointing at the same entry it pointed at before (appending cannot move it).

  * an id already in the list is refused, so nothing is added twice;
  * APPLY=1 writes; anything else only reports.

Run by .github/workflows/rotation-append.yml (dispatch only):

    IDS=4301,4302 APPLY=1 python3 rotation_append.py
"""
import json
import os
import sys

import psycopg2

import bot


def main():
    ids = [item.strip() for item in (os.environ.get("IDS") or "").split(",") if item.strip()]
    apply_ = (os.environ.get("APPLY") or "0").strip() == "1"
    if not ids:
        print("nothing to add: pass IDS=id,id,...")
        return 1
    if any(not i.lstrip("-").isdigit() for i in ids):
        print("every id must be a number")
        return 1

    conn = psycopg2.connect(bot.store.dsn, connect_timeout=15)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            cur.execute("select key, value from public.bot_kv"
                        " where key in ('repost_rotation_list','repost_rotation_index')"
                        " for update")
            rows = {row[0]: row[1] for row in cur.fetchall()}
            stored = rows.get("repost_rotation_list")
            if isinstance(stored, str):
                stored = json.loads(stored)
            stored = [str(item) for item in (stored or [])]
            index_raw = rows.get("repost_rotation_index")
            if isinstance(index_raw, str):
                try:
                    index_raw = json.loads(index_raw)
                except Exception:
                    pass
            index = int(index_raw or 0)

            already = [i for i in ids if i in stored]
            print("list size before:", len(stored), "| index before:", index)
            print("adding:", ids)
            if already:
                print("refusing: already in the list: %s" % already)
                conn.rollback()
                return 1
            if not apply_:
                print("report only: the list would go from %d to %d entries"
                      % (len(stored), len(stored) + len(ids)))
                print("index after would stay:", index)
                conn.rollback()
                return 0

            new_list = stored + ids
            cur.execute("insert into public.bot_kv (key, value, updated_at)"
                        " values ('repost_rotation_list', %s::jsonb, now())"
                        " on conflict (key) do update set value = excluded.value, updated_at = now()",
                        (json.dumps(new_list),))
            conn.commit()
            print("list size after:", len(new_list), "| index after:", index)
            print("tail:", new_list[-len(ids):])
            return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
