"""Free-tier wrapper: a tiny health endpoint plus the bot's polling loop.

Render's free web service sleeps after ~15 minutes without an inbound request,
so this serves GET /health (for an external 5-minute ping) and runs the bot in a
supervised background thread. Locally you can still run `python bot.py`.
"""
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import bot

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ehalaty-web")

STATE = {"started_at": time.time(), "bot_started": 0, "bot_restarts": 0}


def run_bot_forever():
    while True:
        try:
            STATE["bot_started"] += 1
            bot.main()
            log.warning("bot.main returned, restarting")
        except Exception:
            log.exception("bot crashed, restarting in 5s")
            STATE["bot_restarts"] += 1
        time.sleep(5)


class Handler(BaseHTTPRequestHandler):
    def _send(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/health"):
            self._send({
                "ok": True,
                "service": "ehalaty-bot",
                "uptime_seconds": int(time.time() - STATE["started_at"]),
                "bot_restarts": STATE["bot_restarts"],
            })
        else:
            self._send({"ok": False, "error": "not found"}, 404)

    def log_message(self, *args):
        return


def main():
    port = int(os.environ.get("PORT", "8080"))
    if os.environ.get("TELEGRAM_BOT_TOKEN"):
        threading.Thread(target=run_bot_forever, daemon=True).start()
        log.info("bot thread started")
    else:
        log.error("TELEGRAM_BOT_TOKEN missing: serving /health only")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
