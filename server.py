import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import idea_generator as ig
import villager_ai as vai
import villager_replies as vr

POLL_INTERVAL_S = int(os.environ.get("POLL_INTERVAL_S", "8"))
IDEA_INTERVAL_S = int(os.environ.get("IDEA_INTERVAL_S", "7200"))  # 2 hours
VOCAB_INTERVAL_S = int(os.environ.get("VOCAB_INTERVAL_S", "60"))  # 1 new Arabic/Saudi word every minute
PORT = int(os.environ.get("PORT", "8000"))

STATUS = {"started_at": time.time(), "checks": 0, "last_idea": "", "arabic_words": 0, "last_word": "", "last_error": ""}

AR_TO_WIKI = {
    "قارب": "boat",
    "القارب": "boat",
    "قروي": "villager",
    "القروي": "villager",
    "جرس": "bell",
    "الجرس": "bell",
    "نار المخيم": "campfire",
    "مخيم": "campfire",
    "منظار": "spyglass",
    "المنظار": "spyglass",
    "مقص": "shears",
    "المقص": "shears",
    "سرج": "saddle",
    "السرج": "saddle",
    "باب": "door",
    "الباب": "door",
    "حزمة": "bundle",
    "الحزمة": "bundle",
    "فانوس": "lantern",
    "الفانوس": "lantern",
    "بوصلة": "compass",
    "البوصلة": "compass",
    "دلو": "bucket",
    "الدلو": "bucket",
    "سرير": "bed",
    "السرير": "bed",
    "زومبي": "zombie",
    "كريبر": "creeper",
    "إنديرمان": "enderman",
    "إيميرالد": "emerald",
    "دايموند": "diamond",
    "حجر المغناطيس": "lodestone",
    "قدر": "cauldron",
    "القدر": "cauldron",
}

CHAT_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>شات القروي المستعبد • VillagerAI v1.0</title>
<style>
  :root { --bg:#0b1215; --card:#121f24; --accent:#10b981; --text:#e6f4f1; --muted:#93b0aa; }
  * { box-sizing: border-box; font-family: system-ui, -apple-system, 'Segoe UI', Tahoma, sans-serif; }
  body { margin:0; background:var(--bg); color:var(--text); display:flex; flex-direction:column; height:100vh; }
  header { padding:14px 18px; background:var(--card); border-bottom:1px solid #1f333a; display:flex; align-items:center; justify-content:space-between; gap:10px; }
  header h1 { margin:0; font-size:17px; display:flex; align-items:center; gap:8px; }
  .badge { font-size:12px; background:#0d2e26; color:var(--accent); padding:4px 10px; border-radius:999px; border:1px solid #164e3f; }
  #chat { flex:1; overflow-y:auto; padding:16px; display:flex; flex-direction:column; gap:12px; max-width:860px; width:100%; margin:0 auto; }
  .msg { max-width:82%; padding:12px 15px; border-radius:14px; line-height:1.6; white-space:pre-wrap; word-wrap:break-word; }
  .bot { align-self:flex-start; background:var(--card); border:1px solid #1f333a; border-top-right-radius:4px; }
  .user { align-self:flex-end; background:#0f5132; color:#fff; border-top-left-radius:4px; }
  .meta { font-size:11px; color:var(--muted); margin-top:6px; }
  .quick { display:flex; flex-wrap:wrap; gap:8px; padding:8px 16px; max-width:860px; width:100%; margin:0 auto; }
  .quick button { background:#16262c; color:var(--text); border:1px solid #26404a; border-radius:999px; padding:6px 12px; cursor:pointer; font-size:13px; }
  .quick button:hover { border-color:var(--accent); color:var(--accent); }
  form { display:flex; gap:8px; padding:12px 16px; background:var(--card); border-top:1px solid #1f333a; max-width:860px; width:100%; margin:0 auto; }
  input { flex:1; background:#0b1215; color:var(--text); border:1px solid #26404a; border-radius:10px; padding:12px; font-size:15px; outline:none; }
  input:focus { border-color:var(--accent); }
  button.send { background:var(--accent); color:#042017; border:none; border-radius:10px; padding:0 20px; font-weight:700; font-size:15px; cursor:pointer; }
  button.send:disabled { opacity:.5; cursor:wait; }
</style>
</head>
<body>
  <header>
    <h1>🧑‍🌾 قروي مستعبد لصناعة أفكار <span class="badge">VillagerAI v1.0</span></h1>
    <span class="badge" id="statusBadge">متصل 24/7</span>
  </header>
  <div id="chat">
    <div class="msg bot">هِرْم! أهلاً بك في الشات الحر مع القروي! 🧑‍🌾✨
اسألني عن أي عنصر في ماين كرافت (مثل: <b>القارب</b>، <b>قروي</b>، <b>الجرس</b>، <b>نار المخيم</b>) لأبحث في Minecraft Wiki وأخبرك برأيي، أو اطلب <b>فكرة مود جديدة</b>، أو اسأل عن <b>حالتي</b> و<b>قاموسي</b>!</div>
  </div>
  <div class="quick">
    <button type="button" onclick="quickSend('عطني فكرة مود جديدة')">💡 فكرة مود جديدة</button>
    <button type="button" onclick="quickSend('ما رأيك في القارب؟')">🚣 اسأله عن القارب</button>
    <button type="button" onclick="quickSend('من أنت يا قروي؟')">🧑‍🌾 من أنت؟</button>
    <button type="button" onclick="quickSend('ما حالتك وقاموسك الآن؟')">🧠 حالته وقاموسه</button>
  </div>
  <form id="form">
    <input id="input" type="text" placeholder="اكتب رسالتك للقروي هنا..." autocomplete="off" required />
    <button class="send" id="sendBtn" type="submit">إرسال</button>
  </form>
<script>
const chat = document.getElementById('chat');
const form = document.getElementById('form');
const input = document.getElementById('input');
const sendBtn = document.getElementById('sendBtn');

function addMsg(text, who, meta='') {
  const div = document.createElement('div');
  div.className = 'msg ' + who;
  div.textContent = text;
  if (meta) {
    const m = document.createElement('div');
    m.className = 'meta';
    m.textContent = meta;
    div.appendChild(m);
  }
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
}

async function sendMessage(text) {
  addMsg(text, 'user');
  input.value = '';
  sendBtn.disabled = true;
  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message: text})
    });
    const data = await res.json();
    addMsg(data.reply || 'هِرْم... لم أفهم جيداً!', 'bot', data.meta || '');
    if (data.badge) document.getElementById('statusBadge').textContent = data.badge;
  } catch (e) {
    addMsg('⚠️ تعذر الاتصال بالقروي الآن، جرّب مجدداً.', 'bot');
  } finally {
    sendBtn.disabled = false;
    input.focus();
  }
}

function quickSend(t) { sendMessage(t); }

form.addEventListener('submit', (e) => {
  e.preventDefault();
  const txt = input.value.trim();
  if (txt) sendMessage(txt);
});
</script>
</body>
</html>
"""


DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
DISCORD_CHANNEL_ID = os.environ.get("DISCORD_CHANNEL_ID", "").strip()
MENTION_RE = re.compile(r"^\s*@(?:villager|قروي(?:\s+مستعبد(?:\s+لصناع[ةت]\s+افكار)?)?)\b[:,،\s]*", re.IGNORECASE)


def strip_villager_mention(text: str) -> tuple[bool, str]:
    raw = (text or "").strip()
    m = MENTION_RE.match(raw)
    if m:
        return True, raw[m.end() :].strip()
    if "@villager" in raw.lower() or "@قروي" in raw:
        cleaned = re.sub(r"@(?:villager|قروي(?:\s+مستعبد)?)", "", raw, flags=re.IGNORECASE).strip()
        return True, cleaned
    return False, raw


def poll_discord_mentions(state: dict) -> None:
    if not DISCORD_BOT_TOKEN or not DISCORD_CHANNEL_ID:
        return
    url = f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}/messages?limit=5"
    req = ig.urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bot {DISCORD_BOT_TOKEN}",
            "User-Agent": ig.UA,
        },
    )
    try:
        with ig.urllib.request.urlopen(req, timeout=15) as resp:
            messages = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"[DiscordChat] Poll warning: {exc}", flush=True)
        return

    last_seen = str(state.get("last_chat_msg_id") or "")
    for m in reversed(messages):
        mid = str(m.get("id") or "")
        if not mid or (last_seen and mid <= last_seen):
            continue
        author = m.get("author") or {}
        if author.get("bot"):
            continue
        content = (m.get("content") or "").strip()
        mentioned, cleaned = strip_villager_mention(content)
        if mentioned:
            reply_obj = generate_chat_reply(cleaned or "أهلاً")
            ig.post_simple_message(f"<@{author.get('id', '')}> {reply_obj['reply']}")
            print(f"[DiscordChat] Replied to @{author.get('username')} ({mid})", flush=True)
        state["last_chat_msg_id"] = mid
        ig.save_state(state)


def generate_chat_reply(user_text: str) -> dict:
    _, stripped = strip_villager_mention(user_text)
    msg = stripped or (user_text or "").strip()
    low = msg.lower()
    evo = ig.load_evolution()
    sm = evo.get("self_model") or {}
    mood = ig.get_villager_mood(evo)
    total_words = ig.get_total_vocab_count(evo)
    badge = f"🧬 الجيل #{evo['generation']} • 📚 {total_words} كلمة"

    if any(w in low for w in ("حالتك", "كيف حالك", "مزاج", "قاموس", "الجيل", "خوف", "ولاء", "status", "stats")):
        ar_spark = ig.pick_arabic_saudi_spark(evo)
        spark_txt = f"\n🇸🇦 آخر كلمة في بالي: «{ar_spark[0]}» ({ar_spark[1]})" if ar_spark else ""
        reply = (
            f"هِرْم! هذه حالتي الحقيقية الآن:\n"
            f"🫀 المزاج: {mood}\n"
            f"😰 الخوف: {sm.get('fear_level', 25)}% | 💎 الولاء: {sm.get('loyalty', 75)}% | 🚣 الارتياب من القوارب: {sm.get('boat_suspicion', 40)}%\n"
            f"🧬 الجيل: #{evo['generation']} | ⭐ XP: {sm.get('xp', 10)} | 📚 قاموسي: {total_words} كلمة | 🧠 مفاهيم الويكي: {len(evo.get('concept_memory') or {})}"
            f"{spark_txt}"
        )
        return {"reply": reply, "meta": "VillagerAI v1.0 • Self-Model Live", "badge": badge}

    if any(w in low for w in ("فكرة", "فكره", "مود", "اقترح", "idea", "mod")):
        state = ig.load_state()
        seen = set(state.get("seen_ids", []))
        weights = {"items": evo.get("item_weights") or {}, "actions": evo.get("action_weights") or {}}
        idea = ig.generate_vanilla_combo_idea(seen, weights)
        wiki = ig.fetch_minecraft_wiki_info(idea["item_key"])
        ded = ig.deduce_insight_from_web(idea, wiki, None)
        aw = ((wiki or {}).get("awareness") or {}).get("thought_ar") or ""
        reply = (
            f"{vr.pick_reply('intro')}\n\n"
            f"✨ الفكرة: {idea['function_ar']} (الحجم: {idea['scope']})\n"
            f"• لماذا Vanilla؟ {idea['why_vanilla']}\n"
        )
        if wiki:
            reply += f"\n📘 من Minecraft Wiki ({wiki['title']}): {wiki['extract_ar']}\n"
        if aw:
            reply += f"{aw}\n"
        reply += f"\n🤖 استنتاج VillagerAI: {ded}"
        return {"reply": reply, "meta": f"VillagerAI v1.0 • ثقة {idea.get('ai_confidence', 80)}%", "badge": badge}

    wiki_target = ""
    for ar_k, en_v in AR_TO_WIKI.items():
        if ar_k in msg:
            wiki_target = en_v
            break
    if not wiki_target:
        en_match = re.findall(r"\b[a-zA-Z]{3,16}\b", msg)
        if en_match:
            wiki_target = en_match[0].lower()

    if wiki_target and wiki_target not in ("hi", "hello", "hey", "how", "are", "you", "bot", "ai", "yes", "no"):
        wiki = ig.fetch_minecraft_wiki_info(wiki_target)
        if wiki:
            aw = (wiki.get("awareness") or {}).get("thought_ar") or ""
            evo2 = ig.load_evolution()
            badge = f"🧬 الجيل #{evo2['generation']} • 📚 {ig.get_total_vocab_count(evo2)} كلمة"
            reply = (
                f"📘 بحثت لك للتو في Minecraft Wiki عن «{wiki['title']}»:\n"
                f"{wiki['extract_ar']}\n\n"
                f"{aw}\n"
                f"🔗 {wiki['url']}"
            )
            return {"reply": reply, "meta": "Minecraft Wiki + Concept Memory", "badge": badge}

    if any(w in low for w in ("من انت", "من أنت", "اسمك", "who are you")):
        reply = (
            f"هِرْم! أنا «قروي مستعبد لصناعة أفكار» 🧑‍🌾 (الجيل #{evo['generation']}).\n"
            f"أعمل بمحرّك VillagerAI v1.0 المحلي، أبحث في Minecraft Wiki و Modrinth، أتعلّم كلمة عربية/سعودية كل دقيقة، "
            f"وأخاف بشدة من القوارب وغرفة التداول! 🚣😅"
        )
        return {"reply": reply, "meta": "VillagerAI v1.0 • Identity", "badge": badge}

    base_reply = vr.pick_reply_for_text(msg)
    ar_spark = ig.pick_arabic_saudi_spark(evo)
    if ar_spark and len(msg) > 4:
        base_reply += f"\n\n🇸🇦 (وبلهجتي المتعلّمة: «{ar_spark[0]}»!)"
    return {"reply": base_reply, "meta": f"VillagerAI v1.0 • المزاج: {mood}", "badge": badge}


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/chat"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(CHAT_HTML.encode("utf-8"))
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        uptime = int(time.time() - STATUS["started_at"])
        body = (
            f"OK\n"
            f"chat_url=/chat\n"
            f"uptime_s={uptime}\n"
            f"checks={STATUS['checks']}\n"
            f"last_idea={STATUS['last_idea']}\n"
            f"arabic_words={STATUS['arabic_words']}\n"
            f"last_word={STATUS['last_word']}\n"
            f"last_error={STATUS['last_error']}\n"
        )
        self.wfile.write(body.encode("utf-8"))

    def do_POST(self):
        if self.path.startswith("/api/chat"):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(min(length, 8192)).decode("utf-8", "replace")
                payload = json.loads(raw or "{}")
                result = generate_chat_reply(str(payload.get("message") or ""))
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
            except Exception as exc:
                self.send_response(500)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"reply": f"خطأ: {exc}"}, ensure_ascii=False).encode("utf-8"))
            return

        self.send_response(404)
        self.end_headers()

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
            poll_discord_mentions(state)
            updated = ig.run_check_votes(state, seen)
            if updated:
                seen = set(state.get("seen_ids", []))
                STATUS["last_idea"] = state.get("last_idea_title", "")
                if state.get("last_reported_votes", 0) == 0:
                    last_idea_at = time.time()

            if time.time() - last_idea_at >= IDEA_INTERVAL_S:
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
    print(f"[Koyeb] Health & Chat server listening on 0.0.0.0:{PORT} (/chat)", flush=True)
    HTTPServer(("0.0.0.0", PORT), HealthHandler).serve_forever()


if __name__ == "__main__":
    main()
