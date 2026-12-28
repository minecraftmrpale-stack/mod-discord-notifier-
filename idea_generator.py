import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import villager_replies as vr

WEBHOOK_URL = os.environ.get("IDEA_WEBHOOK_URL") or os.environ.get("DISCORD_WEBHOOK_URL", "")
WEBHOOK_URL = WEBHOOK_URL.strip()
STATE_FILE = "idea_state.json"

UA = "idea-generator-bot/2.0 (https://github.com/minecraftmrpale-stack/mod-discord-notifier-)"

CREATIVE_TWISTS = [
    "حوّل الفكرة إلى مود بسيط وممتع يغيّر أسلوب اللعب من أول دقيقة.",
    "ادمجها مع نظام مكافآت/تحدي يجعل اللاعبين يتنافسون عليها.",
    "اجعلها تعمل بآلية غير متوقعة تفاجئ اللاعب عند الاستخدام الأول.",
    "اربطها بعالم النذر أو الإند لتعطي سبباً جديداً للاستكشاف.",
    "صمّمها كـ فيديو تحدٍ قصير (Short) يجذب المشاهدين من أول 3 ثوانٍ.",
    "أضف نسخة Hardcore منها ترفع مستوى المخاطرة والمتعة.",
]

FALLBACK_IDEAS = [
    {
        "id": "fb:gravity-shoes",
        "source": "Curated Spark",
        "title": "أحذية تعكس الجاذبية عند القفز المزدوج",
        "summary": "ميكانيك يغيّر طريقة استكشاف الكهوف والمباني بالكامل — فكرة بصرية رهيبة وممتعة.",
        "highlights": "تعمل عند القفز المزدوج، ممتازة للكهوف العميقة، لقطات بصرية رهيبة للفيديوهات.",
        "url": "",
        "category": "فكرة مود / فيديو",
    },
    {
        "id": "fb:echo-memory",
        "source": "Curated Spark",
        "title": "موب يقلّد آخر صوت أو حركة فعلها اللاعب",
        "summary": "كائن غامض يتعلم من تصرفاتك ويخلق لحظات مرعبة ومضحكة غير متكررة.",
        "highlights": "يتتبع أسلوب لعبك، يخلق مواقف غير متوقعة، مثالي لفيديوهات التحديات.",
        "url": "",
        "category": "فكرة مود غير مستهلكة",
    },
    {
        "id": "fb:living-inventory",
        "source": "Curated Spark",
        "title": "شنطة حيّة تتغير قدراتها حسب البايوم",
        "summary": "في الصحراء تحفظ الماء، في الجليد تجمّد العناصر، وفي النذر تحمي الأدوات من الحرق.",
        "highlights": "تتفاعل مع كل بايوم، تحمي الموارد، إضافة ذكية ومختلفة عن شنط التخزين العادية.",
        "url": "",
        "category": "فكرة مود مبتكرة",
    },
    {
        "id": "fb:time-freeze-arrow",
        "source": "Curated Spark",
        "title": "سهم يجمّد الوقت داخل دائرة صغيرة لـ 4 ثوانٍ",
        "summary": "يوقف الموبز والأسهم الأخرى في الهواء ويعطي لقطات سينمائية مذهلة.",
        "highlights": "يجمّد الموبز والمقذوفات، مثالي للقتال واللقطات السينمائية في Shorts.",
        "url": "",
        "category": "فكرة مود / Short",
    },
]

POLL_LABELS = {
    1: "🔥 فكرة نارية — اصنعها!",
    2: "💎 مبتكرة وغير مستهلكة",
    3: "🎥 تصلح لفيديو يوتيوب",
    4: "🎮 أريد تجربتها الآن",
    5: "🛠️ تحتاج تعديل/تطوير",
    6: "⏭️ مرّر — أريد فكرة أخرى",
}

VOTE_CATEGORY_MAP = {
    1: "fire",
    2: "gem",
    3: "video",
    4: "play",
    5: "improve",
    6: "skip",
}


def _get_json(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _is_mostly_arabic(text: str) -> bool:
    if not text:
        return False
    ar_chars = sum(1 for ch in text if "\u0600" <= ch <= "\u06FF")
    latin_chars = sum(1 for ch in text if ("a" <= ch.lower() <= "z"))
    return ar_chars > 0 and ar_chars >= latin_chars * 0.5


def _translate_chunk_mymemory(chunk: str) -> str:
    url = "https://api.mymemory.translated.net/get?langpair=en|ar&q=" + urllib.parse.quote(chunk)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if int(data.get("responseStatus") or 0) == 200:
        out = (data.get("responseData") or {}).get("translatedText") or ""
        out = out.strip()
        if out and _is_mostly_arabic(out):
            return out
    return ""


def _translate_chunk_google(chunk: str) -> str:
    url = (
        "https://translate.googleapis.com/translate_a/single"
        "?client=gtx&sl=auto&tl=ar&dt=t&q=" + urllib.parse.quote(chunk)
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0]).strip()
    return out if _is_mostly_arabic(out) else ""


def translate_to_arabic(text: str) -> str:
    clean = (text or "").strip()
    if not clean or _is_mostly_arabic(clean):
        return clean

    translated_lines = []
    for raw_line in clean.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        prefix = ""
        body = line
        if body.startswith("• "):
            prefix = "• "
            body = body[2:].strip()
        chunk = body[:420]
        if _is_mostly_arabic(chunk):
            translated_lines.append(f"{prefix}{chunk}")
            continue

        out = ""
        try:
            out = _translate_chunk_mymemory(chunk)
        except Exception as exc:
            print(f"[Translate/MyMemory] Warning: {exc}", file=sys.stderr)

        if not out:
            try:
                out = _translate_chunk_google(chunk)
            except Exception as exc:
                print(f"[Translate/Google] Warning: {exc}", file=sys.stderr)

        translated_lines.append(f"{prefix}{out or chunk}")

    return "\n".join(translated_lines)


def extract_key_points_from_markdown(body: str, max_points: int = 5) -> str:
    if not body:
        return ""

    text = body
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[*_`#>|]+", " ", text)

    bullets = []
    sentences = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if len(line) < 18:
            continue
        lower = line.lower()
        if any(skip in lower for skip in ("discord", "curseforge", "patreon", "ko-fi", "sponsor", "license", "installation", "requires fabric", "how to install", "credits", "faq", "config library", "my other mods", "required!", "dependency", "donate")):
            continue
        if raw_line.lstrip().startswith(("-", "•", "*")):
            bullets.append(line.lstrip("-•* ").strip()[:160])
        else:
            sentences.append(line[:200])

    picked = bullets[:max_points] if bullets else sentences[:max_points]
    if not picked:
        return ""
    return "\n".join(f"• {p}" for p in picked)


def fetch_modrinth_project_details(slug_or_id: str) -> tuple[str, str, str, str]:
    if not slug_or_id:
        return "", "", "", ""
    try:
        proj = _get_json(f"https://api.modrinth.com/v2/project/{urllib.parse.quote(slug_or_id)}", timeout=12)
        icon_url = (proj.get("icon_url") or "").strip()
        gallery = proj.get("gallery") or []
        banner_url = ""
        if gallery:
            first_img = gallery[0]
            banner_url = (first_img.get("url") or first_img.get("raw_url") or "").strip()
        return (proj.get("description") or "").strip(), (proj.get("body") or "").strip(), icon_url, banner_url
    except Exception as exc:
        print(f"[ModrinthDetails] Warning for {slug_or_id}: {exc}", file=sys.stderr)
        return "", "", "", ""


def fetch_modrinth_fresh_ideas() -> list[dict]:
    ideas = []
    queries = [
        ("newest", "Modrinth • أحدث الأفكار الصاعدة", 0),
        ("follows", "Modrinth • رائج حالياً", random.choice([0, 20, 40])),
    ]
    for index_mode, source_label, offset in queries:
        facets = urllib.parse.quote('[["project_type:mod"]]')
        url = (
            f"https://api.modrinth.com/v2/search"
            f"?facets={facets}&index={index_mode}&limit=20&offset={offset}"
        )
        data = _get_json(url)
        for hit in data.get("hits", []):
            pid = (hit.get("project_id") or "").strip()
            slug = (hit.get("slug") or pid).strip()
            title = (hit.get("title") or "").strip()
            desc = (hit.get("description") or "").strip()
            downloads = int(hit.get("downloads") or 0)
            if not pid or not title:
                continue
            if index_mode == "follows" and downloads > 250000:
                continue
            ideas.append(
                {
                    "id": f"mr:{pid}",
                    "slug": slug,
                    "source": source_label,
                    "title": title,
                    "summary": desc[:500],
                    "url": f"https://modrinth.com/mod/{slug}",
                    "category": ", ".join((hit.get("categories") or [])[:3]) or "minecraft",
                    "downloads": downloads,
                    "icon_url": hit.get("icon_url"),
                }
            )
    return ideas


def fetch_hackernews_trend_ideas() -> list[dict]:
    ideas = []
    story_ids = _get_json("https://hacker-news.firebaseio.com/v0/topstories.json")[:20]
    random.shuffle(story_ids)
    for sid in story_ids[:6]:
        try:
            item = _get_json(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=10)
            if not item or item.get("type") != "story":
                continue
            title = (item.get("title") or "").strip()
            if not title:
                continue
            score = int(item.get("score") or 0)
            ideas.append(
                {
                    "id": f"hn:{sid}",
                    "source": f"Hacker News • ترند ({score} نقطة)",
                    "title": title,
                    "summary": "موضوع تقني/إبداعي رائج الآن — كيف تحوّله إلى محتوى أو فكرة مشروع مختلفة قبل غيرك؟",
                    "url": item.get("url") or f"https://news.ycombinator.com/item?id={sid}",
                    "category": "ترند عالمي",
                }
            )
        except Exception:
            continue
    return ideas


def enrich_and_translate_idea(idea: dict) -> dict:
    enriched = dict(idea)
    raw_summary = (enriched.get("summary") or "").strip()
    highlights_en = (enriched.get("highlights") or "").strip()

    if enriched.get("id", "").startswith("mr:") and enriched.get("slug"):
        full_summary, body_md, icon_url, banner_url = fetch_modrinth_project_details(enriched["slug"])
        if full_summary:
            raw_summary = full_summary
        if body_md:
            highlights_en = extract_key_points_from_markdown(body_md, max_points=5)
        if icon_url and not enriched.get("icon_url"):
            enriched["icon_url"] = icon_url
        if banner_url:
            enriched["banner_url"] = banner_url

    if not enriched.get("icon_url"):
        logo_prompt = urllib.parse.quote(
            f"clean minecraft mod icon logo for {enriched.get('title', 'minecraft mod')}, pixel art, dark background, no text"
        )
        enriched["icon_url"] = f"https://image.pollinations.ai/prompt/{logo_prompt}?width=512&height=512&nologo=true"

    enriched["summary_ar"] = translate_to_arabic(raw_summary) if raw_summary else ""
    if enriched.get("id", "").startswith("hn:"):
        enriched["title_ar"] = translate_to_arabic(enriched.get("title", ""))
    if highlights_en:
        enriched["highlights_ar"] = translate_to_arabic(highlights_en)
    return enriched


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if content:
                return json.loads(content)
    return {"seen_ids": []}


def save_state(state: dict) -> None:
    seen = state.get("seen_ids", [])
    if len(seen) > 300:
        state["seen_ids"] = seen[-300:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")


def pick_idea(seen: set[str]) -> dict:
    pool: list[dict] = []
    try:
        pool.extend(fetch_modrinth_fresh_ideas())
    except Exception as exc:
        print(f"[Modrinth] Warning: {exc}", file=sys.stderr)

    if len(pool) < 5 or random.random() < 0.30:
        try:
            pool.extend(fetch_hackernews_trend_ideas())
        except Exception as exc:
            print(f"[HackerNews] Warning: {exc}", file=sys.stderr)

    fresh = [idea for idea in pool if idea["id"] not in seen]
    chosen = random.choice(fresh) if fresh else None
    if not chosen:
        fb_fresh = [idea for idea in FALLBACK_IDEAS if idea["id"] not in seen]
        chosen = random.choice(fb_fresh) if fb_fresh else random.choice(FALLBACK_IDEAS)

    return enrich_and_translate_idea(chosen)


def _webhook_with_wait(webhook_url: str) -> str:
    sep = "&" if "?" in webhook_url else "?"
    return f"{webhook_url}{sep}wait=true"


def _webhook_message_url(webhook_url: str, message_id: str) -> str:
    base = webhook_url.split("?", 1)[0].rstrip("/")
    return f"{base}/messages/{message_id}"


def fetch_last_poll_counts(state: dict) -> tuple[str | None, dict[int, int] | None, bool]:
    last_msg_id = (state.get("last_message_id") or "").strip()
    if not last_msg_id or not WEBHOOK_URL:
        return None, None, True

    msg_url = _webhook_message_url(WEBHOOK_URL, last_msg_id)
    try:
        req = urllib.request.Request(msg_url, headers={"User-Agent": UA}, method="GET")
        with urllib.request.urlopen(req, timeout=15) as resp:
            msg = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            print(f"[PollCheck] Message {last_msg_id} not found (404) — will post fresh idea.", file=sys.stderr)
            return last_msg_id, None, True
        print(f"[PollCheck] HTTP {exc.code} inspecting {last_msg_id}: {exc.reason}", file=sys.stderr)
        return None, None, False
    except Exception as exc:
        print(f"[PollCheck] Could not inspect previous message: {exc}", file=sys.stderr)
        return None, None, False

    results = (msg.get("poll") or {}).get("results") or {}
    counts: dict[int, int] = {}
    for entry in results.get("answer_counts") or []:
        ans_id = entry.get("id")
        if ans_id is not None:
            counts[int(ans_id)] = int(entry.get("count") or 0)
    return last_msg_id, counts, False


def delete_webhook_message(message_id: str) -> None:
    msg_url = _webhook_message_url(WEBHOOK_URL, message_id)
    try:
        del_req = urllib.request.Request(msg_url, headers={"User-Agent": UA}, method="DELETE")
        with urllib.request.urlopen(del_req, timeout=15):
            print(f"[SkipCheck] Deleted skipped message {message_id}.")
    except Exception as exc:
        print(f"[SkipCheck] Could not delete skipped message: {exc}", file=sys.stderr)


def post_vote_summary(idea_title: str, counts: dict[int, int]) -> int:
    positive = {k: v for k, v in counts.items() if k in range(1, 6) and v > 0}
    total = sum(positive.values())
    if total == 0:
        return 0
    top_id = max(positive, key=lambda k: positive[k])
    reaction = vr.pick_reply(VOTE_CATEGORY_MAP.get(top_id, "chat"))
    lines = [
        f"🧑‍🌾 {reaction}",
        f"\n📊 **تحديث التصويت على:** {idea_title or 'آخر فكرة'}",
    ]
    for k, v in sorted(positive.items(), key=lambda x: -x[1]):
        lines.append(f"- {POLL_LABELS.get(k, str(k))}: **{v}**")
    lines.append(f"\n🏆 **الأكثر تصويتاً الآن:** {POLL_LABELS.get(top_id, '')}")

    payload = {"content": "\n".join(lines)[:2000]}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status


def post_skip_notice() -> None:
    try:
        payload = {"content": vr.pick_reply("skip")}
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            WEBHOOK_URL,
            data=data,
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15):
            pass
    except Exception as exc:
        print(f"[SkipNotice] Warning: {exc}", file=sys.stderr)


def check_and_handle_skip_vote(state: dict) -> bool:
    last_msg_id, counts, missing = fetch_last_poll_counts(state)
    if missing or not last_msg_id or counts is None:
        return False

    skip_votes = counts.get(6, 0)
    if skip_votes > 0:
        print(f"[SkipCheck] Previous idea received {skip_votes} skip vote(s) — replacing it.")
        delete_webhook_message(last_msg_id)
        return True
    return False


def post_idea_with_poll(idea: dict) -> tuple[int, str]:
    if not WEBHOOK_URL:
        raise RuntimeError("IDEA_WEBHOOK_URL (or DISCORD_WEBHOOK_URL) is missing.")

    twist = random.choice(CREATIVE_TWISTS)
    summary_ar = (idea.get("summary_ar") or idea.get("summary") or "فكرة جديدة تم رصدها الآن.").strip()
    highlights_ar = (idea.get("highlights_ar") or "").strip()

    summary_label = "📝 الملخص (مترجم):" if _is_mostly_arabic(summary_ar) else "📝 الملخص:"
    desc_lines = [f"**{summary_label}**\n{summary_ar}"]
    if highlights_ar:
        hl_label = "🔑 أهم النقاط من الوصف (مترجمة):" if _is_mostly_arabic(highlights_ar) else "🔑 أهم النقاط من الوصف:"
        desc_lines.append(f"\n**{hl_label}**\n{highlights_ar}")
    if idea.get("downloads") is not None:
        desc_lines.append(f"\n**📊 التحميلات الحالية:** `{idea['downloads']:,}` *(غير مستهلكة!)*")
    desc_lines.append(f"**🏷️ التصنيف:** `{idea.get('category', 'general')}`")
    desc_lines.append(f"\n{vr.pick_reply('iq')}")
    desc_lines.append(f"✨ **اقتراح التطوير:** {twist}")
    desc_lines.append(f"\n🙏 **رجاء القروي:** _{vr.pick_reply('beg')}_")

    display_title = idea.get("title_ar") or idea.get("title") or "فكرة جديدة"
    author_obj = {"name": f"💡 {idea['source']}"[:256]}
    if idea.get("icon_url"):
        author_obj["icon_url"] = idea["icon_url"]

    embed = {
        "author": author_obj,
        "title": f"✨ فكرة جديدة: {display_title}"[:256],
        "description": "\n".join(desc_lines)[:4096],
        "color": 0x10B981,
        "footer": {
            "text": f"قروي مستعبد لصناعة أفكار • {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
        },
    }
    if idea.get("url"):
        embed["url"] = idea["url"]
    if idea.get("icon_url"):
        embed["thumbnail"] = {"url": idea["icon_url"]}
    if idea.get("banner_url"):
        embed["image"] = {"url": idea["banner_url"]}

    payload = {
        "content": vr.pick_reply("intro"),
        "embeds": [embed],
        "poll": {
            "question": {"text": "هِرْم... ما رأيك في الصفقة؟ اضغط للتصويت!"},
            "answers": [
                {"poll_media": {"text": "فكرة نارية — اصنعها!", "emoji": {"name": "🔥"}}},
                {"poll_media": {"text": "مبتكرة وغير مستهلكة", "emoji": {"name": "💎"}}},
                {"poll_media": {"text": "تصلح لفيديو يوتيوب", "emoji": {"name": "🎥"}}},
                {"poll_media": {"text": "أريد تجربتها الآن", "emoji": {"name": "🎮"}}},
                {"poll_media": {"text": "تحتاج تعديل/تطوير", "emoji": {"name": "🛠️"}}},
                {"poll_media": {"text": "مرّر — أريد فكرة أخرى", "emoji": {"name": "⏭️"}}},
            ],
            "duration": 24,
            "allow_multiselect": True,
        },
    }

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        _webhook_with_wait(WEBHOOK_URL),
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read().decode("utf-8", "replace").strip()
        msg_id = ""
        if body:
            try:
                msg_id = str(json.loads(body).get("id") or "")
            except Exception:
                msg_id = ""
        return resp.status, msg_id


def run_check_votes(state: dict, seen: set[str]) -> bool:
    last_msg_id, counts, missing = fetch_last_poll_counts(state)

    if missing:
        print("[PollCheck] No active poll message (missing/404) — posting a fresh idea.")
        idea = pick_idea(seen)
        status, new_msg_id = post_idea_with_poll(idea)
        if status in (200, 204):
            state.setdefault("seen_ids", []).append(idea["id"])
            if new_msg_id:
                state["last_message_id"] = new_msg_id
            state["last_idea_title"] = idea["title"]
            state["last_reported_votes"] = 0
            save_state(state)
            print(f"Posted replacement idea: {idea['title']} ({idea['id']}) msg_id={new_msg_id}")
            return True
        return False

    if not last_msg_id or counts is None:
        return False

    if counts.get(6, 0) > 0:
        print(f"[PollCheck] Skip vote detected ({counts.get(6)}) — deleting & posting a new idea.")
        delete_webhook_message(last_msg_id)
        post_skip_notice()
        print("[SkipDelay] Waiting 10 seconds before sending the new idea...")
        time.sleep(10)
        idea = pick_idea(seen)
        status, new_msg_id = post_idea_with_poll(idea)
        if status in (200, 204):
            state.setdefault("seen_ids", []).append(idea["id"])
            if new_msg_id:
                state["last_message_id"] = new_msg_id
            state["last_idea_title"] = idea["title"]
            state["last_reported_votes"] = 0
            save_state(state)
            print(f"Replaced skipped idea with: {idea['title']} ({idea['id']}) msg_id={new_msg_id}")
            return True
        print(f"Unexpected Discord status: {status}", file=sys.stderr)
        return False

    total_pos = sum(v for k, v in counts.items() if k in range(1, 6))
    prev_reported = int(state.get("last_reported_votes") or 0)
    if total_pos > prev_reported:
        status = post_vote_summary(state.get("last_idea_title", ""), counts)
        if status in (200, 204):
            state["last_reported_votes"] = total_pos
            save_state(state)
            print(f"[PollCheck] Posted vote update (total={total_pos}).")
            return True

    print(f"[PollCheck] No new votes (total={total_pos}, skip=0).")
    return False


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    check_votes_only = "--check-votes" in sys.argv
    watch_mode = "--watch" in sys.argv
    state = load_state()
    seen = set(state.get("seen_ids", []))

    if watch_mode:
        interval_s = 10
        duration_s = 240
        deadline = time.time() + duration_s
        checks = 0
        print(f"[Watch] Polling Discord every {interval_s}s for up to {duration_s}s...")
        while True:
            checks += 1
            updated = run_check_votes(state, seen)
            if updated:
                print(f"[Watch] Action taken on check #{checks} — exiting to persist state.")
                return 0
            remaining = deadline - time.time()
            if remaining <= 0:
                print(f"[Watch] Finished {checks} checks with no new votes/skips.")
                return 0
            time.sleep(min(interval_s, remaining))

    if check_votes_only:
        run_check_votes(state, seen)
        return 0

    if not dry_run:
        check_and_handle_skip_vote(state)

    idea = pick_idea(seen)
    if dry_run:
        print(f"[DRY RUN] {idea['source']} | {idea['title']} | {idea.get('url', '')}")
        print("SUMMARY_AR:", idea.get("summary_ar", ""))
        print("HIGHLIGHTS_AR:\n" + idea.get("highlights_ar", ""))
        return 0

    status, msg_id = post_idea_with_poll(idea)
    if status in (200, 204):
        state.setdefault("seen_ids", []).append(idea["id"])
        if msg_id:
            state["last_message_id"] = msg_id
        state["last_idea_title"] = idea["title"]
        state["last_reported_votes"] = 0
        save_state(state)
        print(f"Posted idea: {idea['title']} ({idea['id']}) msg_id={msg_id}")
        return 0

    print(f"Unexpected Discord status: {status}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
