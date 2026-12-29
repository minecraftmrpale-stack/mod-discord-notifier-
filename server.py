import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import idea_generator as ig

POLL_INTERVAL_S = int(os.environ.get("POLL_INTERVAL_S", "8"))
IDEA_INTERVAL_S = int(os.environ.get("IDEA_INTERVAL_S", "7200"))  # 2 hours
VOCAB_INTERVAL_S = int(os.environ.get("VOCAB_INTERVAL_S", "60"))  # 1 new Arabic/Saudi word every minute
PORT = int(os.environ.get("PORT", "8000"))

STATUS = {"started_at": time.time(), "checks": 0, "last_idea": "", "arabic_words": 0, "total_words": 0, "last_word": "", "last_error": "", "last_trigger_at": 0.0}
FORCE_POST = threading.Event()


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/post-now"):
            now = time.time()
            if now - STATUS["last_trigger_at"] < 15:
                self.send_response(429)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write("Wait 15s between manual triggers.\n".encode("utf-8"))
                return
            STATUS["last_trigger_at"] = now
            FORCE_POST.set()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("OK: Posting fresh 3-idea pack to Discord now!\n".encode("utf-8"))
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        uptime = int(time.time() - STATUS["started_at"])
        evo_now = ig.load_evolution()
        ar_cnt = len(evo_now.get("arabic_vocab") or {})
        tot_cnt = ig.get_total_vocab_count(evo_now)
        STATUS["arabic_words"] = ar_cnt
        STATUS["total_words"] = tot_cnt
        body = (
            f"OK\n"
            f"uptime_s={uptime}\n"
            f"checks={STATUS['checks']}\n"
            f"last_idea={STATUS['last_idea']}\n"
            f"arabic_words={ar_cnt}\n"
            f"total_words={tot_cnt}\n"
            f"last_word={STATUS['last_word']}\n"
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
    STATUS["arabic_words"] = len((ig.load_evolution().get("arabic_vocab") or {}))
    last_idea_at = time.time()
    last_vocab_at = 0.0

    print(
        f"[Koyeb] Starting 24/7 loop: poll every {POLL_INTERVAL_S}s, new idea every {IDEA_INTERVAL_S}s, vocab every {VOCAB_INTERVAL_S}s",
        flush=True,
    )

    if not state.get("last_message_id"):
        try:
            pack = ig.build_idea_pack(seen, state)
            status, msg_id = ig.post_idea_pack_with_poll(pack)
            if status in (200, 204):
                ig._save_pack_to_state(state, pack, msg_id)
                seen = set(state.get("seen_ids", []))
                STATUS["last_idea"] = pack["title"]
                last_idea_at = time.time()
                print(f"[Koyeb] Posted initial 3-idea pack: {pack['title']}", flush=True)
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

            if FORCE_POST.is_set() or (time.time() - last_idea_at >= IDEA_INTERVAL_S):
                FORCE_POST.clear()
                pack = ig.build_idea_pack(seen, state)
                status, msg_id = ig.post_idea_pack_with_poll(pack)
                if status in (200, 204):
                    ig._save_pack_to_state(state, pack, msg_id)
                    seen = set(state.get("seen_ids", []))
                    STATUS["last_idea"] = pack["title"]
                    last_idea_at = time.time()
                    print(f"[Koyeb] Scheduled 3-idea pack posted: {pack['title']}", flush=True)

            if time.time() - last_vocab_at >= VOCAB_INTERVAL_S:
                learned = ig.learn_arabic_or_saudi_word()
                last_vocab_at = time.time()
                if learned:
                    w, m = learned
                    STATUS["last_word"] = f"{w}: {m}"
                    STATUS["arabic_words"] = len((ig.load_evolution().get("arabic_vocab") or {}))
                    print(f"[Vocab/1m] Learned Arabic/Saudi word: {w} -> {m} (total={STATUS['arabic_words']})", flush=True)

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
