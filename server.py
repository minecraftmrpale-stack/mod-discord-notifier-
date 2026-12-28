import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import idea_generator as ig

POLL_INTERVAL_S = int(os.environ.get("POLL_INTERVAL_S", "8"))
IDEA_INTERVAL_S = int(os.environ.get("IDEA_INTERVAL_S", "7200"))  # 2 hours
PORT = int(os.environ.get("PORT", "8000"))

STATUS = {"started_at": time.time(), "checks": 0, "last_idea": "", "last_error": ""}


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        uptime = int(time.time() - STATUS["started_at"])
        body = (
            f"OK\n"
            f"uptime_s={uptime}\n"
            f"checks={STATUS['checks']}\n"
            f"last_idea={STATUS['last_idea']}\n"
            f"last_error={STATUS['last_error']}\n"
        )
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, format, *args):
        return


def bot_loop():
    if not ig.WEBHOOK_URL:
        STATUS["last_error"] = "IDEA_WEBHOOK_URL (or DISCORD_WEBHOOK_URL) is missing!"
        print(STATUS["last_error"], flush=True)
        return

    state = ig.load_state()
    seen = set(state.get("seen_ids", []))
    STATUS["last_idea"] = state.get("last_idea_title", "")
    last_idea_at = time.time()

    print(
        f"[Koyeb] Starting 24/7 loop: poll every {POLL_INTERVAL_S}s, new idea every {IDEA_INTERVAL_S}s",
        flush=True,
    )

    if not state.get("last_message_id"):
        try:
            idea = ig.pick_idea(seen)
            status, msg_id = ig.post_idea_with_poll(idea)
            if status in (200, 204):
                seen.add(idea["id"])
                state.setdefault("seen_ids", []).append(idea["id"])
                if msg_id:
                    state["last_message_id"] = msg_id
                state["last_idea_title"] = idea["title"]
                state["last_reported_votes"] = 0
                ig.save_state(state)
                STATUS["last_idea"] = idea["title"]
                last_idea_at = time.time()
                print(f"[Koyeb] Posted initial idea: {idea['title']}", flush=True)
        except Exception as exc:
            STATUS["last_error"] = str(exc)
            print(f"[Koyeb] Initial post error: {exc}", flush=True)

    while True:
        try:
            STATUS["checks"] += 1
            updated = ig.run_check_votes(state, seen)
            if updated:
                seen = set(state.get("seen_ids", []))
                STATUS["last_idea"] = state.get("last_idea_title", "")
                if state.get("last_reported_votes", 0) == 0:
                    last_idea_at = time.time()

            if time.time() - last_idea_at >= IDEA_INTERVAL_S:
                idea = ig.pick_idea(seen)
                status, msg_id = ig.post_idea_with_poll(idea)
                if status in (200, 204):
                    seen.add(idea["id"])
                    state.setdefault("seen_ids", []).append(idea["id"])
                    if msg_id:
                        state["last_message_id"] = msg_id
                    state["last_idea_title"] = idea["title"]
                    state["last_reported_votes"] = 0
                    ig.save_state(state)
                    STATUS["last_idea"] = idea["title"]
                    last_idea_at = time.time()
                    print(f"[Koyeb] Scheduled idea posted: {idea['title']}", flush=True)

            STATUS["last_error"] = ""
        except Exception as exc:
            STATUS["last_error"] = str(exc)
            print(f"[Koyeb] Loop error: {exc}", flush=True)

        time.sleep(POLL_INTERVAL_S)


def main():
    t = threading.Thread(target=bot_loop, daemon=True)
    t.start()
    print(f"[Koyeb] Health server listening on 0.0.0.0:{PORT}", flush=True)
    HTTPServer(("0.0.0.0", PORT), HealthHandler).serve_forever()


if __name__ == "__main__":
    main()
