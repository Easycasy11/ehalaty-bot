"""Remove named posts from the channel rotation, without resetting its index.

The rotation list (repost_rotation_list) is read and written in one transaction
together with repost_rotation_index, so the running poller can never see a list
and an index from two different moments:

  * every id in REMOVE must be in the list, or nothing is written at all;
  * the entry the index points at is remembered before the write;
  * after the write the index points at that same entry in the new list, or, if
    it was one of the removed ids, at the first entry that came after it.

Run by .github/workflows/rotation-prune.yml (dispatch only):

    REMOVE=2428,2838,2869 APPLY=1 python3 rotation_prune.py
"""
import json
import os
import sys

import psycopg2

import bot


def main():
    remove = [item.strip() for item in (os.environ.get("REMOVE") or "").split(",") if item.strip()]
    apply = (os.environ.get("APPLY") or "0").strip() == "1"
    if not remove:
        print("nothing to remove: pass REMOVE=id,id,...")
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

            print("list before:", len(stored), "entries | index before:", index)
            missing = [mid for mid in remove if mid not in stored]
            if missing:
                print("REFUSED: these ids are not in the list:", missing)
                print("nothing was written")
                return 1
            if index < 0 or index >= len(stored):
                print("REFUSED: index %s is outside the list" % index)
                return 1

            current = stored[index]
            new_list = [mid for mid in stored if mid not in remove]
            if current in new_list:
                new_index = new_list.index(current)
            else:
                after = [mid for mid in stored[index:] if mid in new_list]
                new_index = new_list.index(after[0]) if after else 0
            target = new_list[new_index] if new_list else "(empty)"
            print("index pointed at:", current)
            print("list after:", len(new_list), "entries | index after:", new_index, "->", target)
            print("removed:", remove)

            if not apply:
                print("APPLY is off: nothing was written")
                return 0
            cur.execute("update public.bot_kv set value = %s::jsonb, updated_at = now()"
                        " where key = 'repost_rotation_list'", (json.dumps(new_list),))
            cur.execute("update public.bot_kv set value = %s::jsonb, updated_at = now()"
                        " where key = 'repost_rotation_index'", (json.dumps(new_index),))
        conn.commit()
        print("written")
        return 0
    except Exception as exc:
        conn.rollback()
        print("failed, rolled back:", exc)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
