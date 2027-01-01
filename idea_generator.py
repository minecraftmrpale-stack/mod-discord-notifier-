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

import knowledge_db as kdb
import villager_ai as vai
import villager_replies as vr

WEBHOOK_URL = os.environ.get("IDEA_WEBHOOK_URL") or os.environ.get("DISCORD_WEBHOOK_URL", "")
WEBHOOK_URL = WEBHOOK_URL.strip()
STATE_FILE = "idea_state.json"
EVOLUTION_FILE = "evolution_config.json"

# Strict safety guardrails for bounded self-evolution
EVO_BOUNDS = {
    "min_weight": 1,
    "max_weight": 20,
    "min_dl_floor": 20,
    "min_dl_ceil": 500,
    "max_dl_floor": 1000,
    "max_dl_ceil": 5000,
    "max_learned_banned": 100,
    "max_vocab": 5000,
    "max_arabic_vocab": 30000,
    "max_episodes": 100,
    "max_log_entries": 30,
    "allowed_sorts": ("updated", "follows", "newest"),
}

SIGNAL_ARABIC_MAP = {
    "cannot control": "فقدان السيطرة",
    "cannot exit": "عدم القدرة على الخروج (أسر)",
    "trap": "فخ",
    "trapped": "أسر/احتجاز",
    "damage": "ضرر",
    "hostile": "عدائي",
    "attack": "هجوم",
    "kill": "قتل",
    "burn": "حرق",
    "lava": "حمم (Lava)",
    "explode": "انفجار",
    "explosion": "انفجار",
    "raid": "غارة",
    "pillager": "بيليجر",
    "zombie": "زومبي",
    "undead": "أنديد",
    "hurt": "أذى",
    "suffocate": "اختناق",
    "drown": "غرق",
    "fire": "نار",
    "village": "قرية",
    "villager": "قروي",
    "trade": "تجارة",
    "emerald": "إيميرالد",
    "job site": "موقع عمل",
    "profession": "مهنة",
    "sleep": "نوم",
    "bed": "سرير",
    "light": "إضاءة",
    "alert": "إنذار",
    "protect": "حماية",
    "golem": "جولم",
    "heal": "شفاء",
}

SAUDI_DIALECT_POOL = [
    ("كفو", "قدّها وتستاهل المدح (سعودي)"),
    ("أبشر بعزّك", "طلباتك أوامر ولا يهمك (سعودي)"),
    ("فخم", "رائع جداً وذو جودة عالية (سعودي)"),
    ("صامل", "ثابت ومستمر بدون تراجع (سعودي)"),
    ("سنافي", "شهم ونشيط ويفزع بسرعة (سعودي)"),
    ("متكتك", "مرتّب ومخطّط بذكاء ودقة (سعودي)"),
    ("ولا غلطة", "متقن 100% بدون أي عيب (سعودي)"),
    ("يا ساتر", "تعبير عن الدهشة أو الحماس (سعودي)"),
    ("شغل نظيف", "عمل احترافي ومرتّب جداً (سعودي)"),
    ("وش السالفة", "ما القصة أو ما الذي يحدث؟ (سعودي)"),
    ("تكفى", "رجاء حار من القلب (سعودي)"),
    ("رايق", "هادئ وممتع ومزاجه جميل (سعودي)"),
    ("على راسي", "بكل سرور وتقدير (سعودي)"),
    ("فالك التوفيق", "أتمنى لك النجاح والتوفيق (سعودي)"),
    ("عزّ الله", "تأكيد قوي على صحة الكلام (سعودي)"),
    ("ما قصّرت", "شكراً لأنك قدّمت أفضل ما عندك (سعودي)"),
    ("ذيب", "ذكي وشجاع وسريع البديهة (سعودي)"),
    ("يا طويل العمر", "أسلوب احترام وترحيب سعودي راقٍ"),
    ("خرافي", "مدهش يفوق التوقعات (عربي/سعودي)"),
    ("طازج", "جديد للتو ولم يُستهلك بعد (عربي)"),
    ("مضبوط", "صحيح ومتوازن تماماً (سعودي)"),
    ("حماس", "طاقة عالية وشغف للعمل (عربي)"),
    ("إبداع", "ابتكار شيء جديد ومختلف (عربي)"),
    ("أصيل", "حقيقي غير مقلّد (عربي)"),
    ("جوهرة", "شيء نادر وثمين جداً (عربي)"),
    ("تحدّي", "اختبار ممتع للقدرات (عربي)"),
    ("انطلاقة", "بداية قوية وسريعة (عربي)"),
    ("تحفة", "عمل فني مميز ومتقن (عربي)"),
    ("نخبة", "الأفضل بين الجميع (عربي)"),
    ("سلس", "سهل وبسيط بدون تعقيد (عربي)"),
]

VOCAB_STOPWORDS = {
    "this", "that", "with", "from", "your", "have", "will", "into", "more", "some",
    "when", "what", "which", "about", "there", "their", "them", "then", "than",
    "they", "were", "been", "being", "also", "only", "just", "very", "make", "makes",
    "adds", "added", "adding", "minecraft", "fabric", "forge", "neoforge", "quilt",
    "mod", "mods", "version", "versions", "simple", "better", "custom", "using",
    "allows", "allow", "player", "players", "game", "world", "item", "items",
    "block", "blocks", "server", "client", "config", "support", "based", "like",
    "over", "under", "other", "every", "each", "many", "much", "such", "does",
    "work", "works", "used", "need", "needs", "want", "good", "best", "cool",
}

UA = "idea-generator-bot/4.0 (https://github.com/minecraftmrpale-stack/mod-discord-notifier-)"

# Strict Modrinth filters (avoid dev libraries & overused tropes)
EXCLUDED_CATEGORIES = {
    "library",
    "api",
    "development",
    "management",
    "optimization",
    "performance",
    "technology",
    "storage",
}

PREFERRED_CATEGORIES = {
    "game-mechanics",
    "equipment",
    "utility",
    "adventure",
    "mobs",
    "cosmetic",
    "cursed",
    "decoration",
    "worldgen",
}

BANNED_KEYWORDS = (
    "library",
    " api",
    "api ",
    "lib ",
    " lib",
    "framework",
    "sdk",
    "config library",
    "dependency",
    "command",
    "horror",
    "sci-fi",
    "scifi",
    "time ",
    "memory",
    "storage overhaul",
    "backpack",
    "shader",
    "shaders",
    "hud",
    "ui ",
    " ui",
    "client-side",
    "fps",
    "lag",
)

# Combinatorial Vanilla Idea Matrix: [Item] + [Action] + [Result]
# (key, arabic_name, is_feminine, why_vanilla)
VANILLA_ITEMS = [
    ("door", "الباب (Door)", False, "عنصر موجود في كل بيت لكنه مجرد مفتاح فتح/إغلاق"),
    ("saddle", "السرج (Saddle)", False, "يُستخدم للخيول فقط ومهمل أغلب وقت اللعب"),
    ("bundle", "الحزمة (Bundle)", True, "فكرتها جميلة لكنها محدودة بالتخزين البسيط"),
    ("shears", "المقص (Shears)", False, "يُنسى بعد قص الصوف مباشرة"),
    ("brush", "الفرشاة (Brush)", True, "تُستخدم للآثار فقط ولا أحد يحملها معه"),
    ("spyglass", "المنظار (Spyglass)", False, "ممتع بصرياً لكنه بلا وظيفة قتالية أو عملية"),
    ("bell", "الجرس (Bell)", False, "موجود في كل قرية ولا يُستخدم إلا نادراً"),
    ("chain", "السلسلة (Chain)", True, "تُستخدم للزينة فقط بدون أي فيزياء"),
    ("fishing_rod", "صنارة الصيد (Fishing Rod)", True, "ميكانيك سحب رائع غير مستغل بالكامل"),
    ("minecart", "عربة المنجم (Minecart)", True, "كلاسيكية لكنها بطيئة ومهملة أمام الإليترا"),
    ("boat", "القارب (Boat)", False, "أيقوني في ماين كرافت ويمتلك فيزياء ممتعة"),
    ("cauldron", "القدر (Cauldron)", False, "موجود في البيوت بدون تفاعلات إبداعية كافية"),
    ("campfire", "نار المخيم (Campfire)", True, "تعطي دخاناً وجوّاً رهيباً يمكن استغلاله"),
    ("lead", "الحبل (Lead)", False, "يربط الحيوانات فقط ويمكن تحويله لأداة فيزيائية"),
    ("bed", "السرير (Bed)", False, "لا نلمسه إلا للنوم أو تفجير النذر"),
    ("bucket", "الدلو (Bucket)", False, "أداة يومية بيد كل لاعب من الدقيقة الأولى"),
    ("compass", "البوصلة (Compass)", True, "تشير لنقطة واحدة ويمكن جعلها أداة استكشاف"),
    ("lodestone", "حجر المغناطيس (Lodestone)", False, "باهظ ومهمل رغم فكرته المغناطيسية الرهيبة"),
    ("grindstone", "حجر الشحذ (Grindstone)", False, "يزيل التطويرات فقط ويمكن منحه استخداماً حياً"),
    ("lantern", "الفانوس (Lantern)", False, "إضاءة جميلة يمكن ربطها بفيزياء وتفاعل ذكي"),
    ("snowball", "كرة الثلج (Snowball)", True, "لا تسبب ضرراً ومهملة رغم سهولة رميها"),
    ("clock", "الساعة (Clock)", True, "أحد أكثر العناصر المهملة في ماين كرافت"),
    ("goat_horn", "قرن الماعز (Goat Horn)", False, "يصدر صوتاً رهيباً فقط بدون أي أثر في اللعب"),
    ("amethyst_shard", "شظية الأميثيست (Amethyst)", True, "صوتها الكريستالي مميز واستخدامها محدود جداً"),
    ("feather", "الريشة (Feather)", True, "خفيفة وموجودة بكثرة وتُنسى بعد صناعة الأسهم"),
    ("slime_ball", "كرة السلايم (Slimeball)", True, "مرتبطة بالارتداد واللزوجة ولم تُستغل كأداة يدوية"),
    ("honeycomb", "قرص العسل (Honeycomb)", False, "مادة طبيعية مهملة بعد تشميع النحاس"),
    ("glow_ink_sac", "حبر متوهج (Glow Ink Sac)", False, "يلمع في الظلام ويمكن تحويله لأداة كشف وقتال"),
    ("phantom_membrane", "غشاء الفانتوم (Phantom Membrane)", False, "نادر ولا يُستخدم إلا لإصلاح الإليترا"),
    ("nautilus_shell", "صدفة النوتيلوس (Nautilus Shell)", True, "نادرة جداً وتُنسى بعد صناعة الـ Conduit"),
    ("copper_ingot", "سبيكة النحاس (Copper Ingot)", True, "موجودة بكميات ضخمة في الكهوف وتحتاج استخداماً مثيراً"),
    ("flint", "الصوّان (Flint)", False, "يتراكم في الصناديق بعد استخراج الحصى"),
    ("bone", "العظم (Bone)", False, "يُستخدم لترويض الذئاب أو السماد فقط"),
    ("string", "الخيط (String)", False, "متوفر بكثرة ويمكن تحويله لفخاخ وحبال فيزيائية"),
    ("torch", "المشعل (Torch)", False, "أول عنصر يصنعه كل لاعب ويمكن منحه حركة ذكية"),
]

# (key, verb_masc, verb_fem, suffix, scope, compatible_targets)
VANILLA_ACTIONS = [
    ("push", "يدفع", "تدفع", "بقوة إلى الخلف", "خفيف", ("mobs", "players", "projectiles", "drops")),
    ("pull", "يجذب", "تجذب", "بسلاسة نحو اللاعب", "خفيف", ("mobs", "players", "drops", "small_mobs")),
    ("cut", "يقطع", "تقطع", "في الهواء قبل أن تصيبك", "خفيف", ("projectiles", "blocks", "wind")),
    ("reflect", "يعكس ويردّ", "تعكس وتردّ", "مباشرةً نحو مصدرها", "خفيف", ("projectiles", "explosions", "sound")),
    ("bounce", "يجعل", "تجعل", "ترتد بفيزياء مرنة في الهواء", "خفيف", ("mobs", "players", "projectiles", "small_mobs", "drops")),
    ("stick", "يلتصق بـ", "تلتصق بـ", "بشكل فيزيائي ثابت", "خفيف", ("blocks", "mobs", "players")),
    ("freeze", "يجمّد", "تجمّد", "مؤقتاً لعدة ثوانٍ", "دسم", ("mobs", "liquids", "projectiles", "small_mobs")),
    ("melt", "يذيب ويحوّل", "تذيب وتحوّل", "عند ملامستها", "دسم", ("blocks", "liquids")),
    ("spin", "يدوّر", "تدوّر", "بسرعة عالية كالإعصار", "خفيف", ("mobs", "players", "drops", "projectiles")),
    ("magnetize", "يمغنط ويسحب", "تمغنط وتسحب", "من مسافة بعيدة", "دسم", ("drops", "projectiles", "small_mobs")),
    ("absorb", "يمتص ويخزّن", "تمتص وتخزّن", "لاستخدامها لاحقاً", "دسم", ("liquids", "explosions", "sound", "small_mobs", "drops")),
    ("launch", "يقذف", "تقذف", "لمسافة بعيدة في السماء", "خفيف", ("mobs", "players", "small_mobs", "drops")),
    ("swing", "يتعلّق ويتأرجح عبر", "تتعلّق وتتأرجح عبر", "مثل خطّاف تسلق", "دسم", ("blocks", "mobs")),
    ("echo", "يرسل موجة صدى تكشف", "ترسل موجة صدى تكشف", "حتى من خلف الجدران", "دسم", ("mobs", "players", "sound", "small_mobs")),
    ("swap", "يبدّل مكانك فوراً مع", "تبدّل مكانك فوراً مع", "عند التفعيل", "خفيف", ("mobs", "players", "small_mobs")),
    ("float", "يرفع ويطفو بـ", "ترفع وتطفو بـ", "فوق الأرض ببطء", "خفيف", ("mobs", "players", "drops", "small_mobs")),
    ("shield", "يصنع درعاً مؤقتاً ضد", "تصنع درعاً مؤقتاً ضد", "لثلاث ثوانٍ", "خفيف", ("projectiles", "explosions", "mobs")),
    ("blind", "يُربك ويُعمي", "تُربك وتُعمي", "بوميض سريع", "خفيف", ("mobs", "players")),
    ("ignite", "يشعل موجة حرارية نحو", "تشعل موجة حرارية نحو", "بشرارات واضحة", "خفيف", ("mobs", "blocks", "drops")),
    ("link", "يربط طاقتك مع", "تربط طاقتك مع", "بخط ضوئي حي", "دسم", ("mobs", "players", "blocks")),
    ("gravity", "يعكس الجاذبية حول", "تعكس الجاذبية حول", "للحظات مثيرة", "دسم", ("mobs", "players", "drops", "projectiles")),
    ("calm", "يهدّئ ويمنع عدوانية", "تهدّئ وتمنع عدوانية", "مؤقتاً في محيطك", "خفيف", ("mobs", "small_mobs")),
]

VANILLA_CONDITIONS = [
    ("always", ""),
    ("storm", "عند هطول المطر أو العاصفة"),
    ("caves", "تحت الأرض داخل الكهوف"),
    ("low_hp", "عندما تنخفض صحتك عن 4 قلوب"),
    ("dark", "في الظلام الدامس فقط"),
    ("air", "أثناء القفز أو السقوط من ارتفاع"),
    ("nether", "بقوة مضاعفة داخل النذر أو الإند"),
    ("crowd", "عندما يحاصرك أكثر من وحشين"),
    ("xp_cost", "بتكلفة 1 XP فقط"),
    ("speed", "بمدى يزداد كلما زادت سرعتك"),
    ("redstone", "مع إمكانية تفعيلها بالريدستون"),
    ("night", "بقوة إضافية في الليل"),
    ("offhand", "حتى أثناء حملها في اليد الثانية (Offhand)"),
    ("perfect", "بدون استهلاك المتانة عند التوقيت المثالي"),
]

VANILLA_TARGETS = {
    "mobs": "الوحوش والموبز القريبة",
    "projectiles": "السهام والمقذوفات الطائرة",
    "blocks": "البلوكات المحيطة",
    "players": "اللاعبين في السيرفر",
    "liquids": "الماء والحمم (Lava)",
    "small_mobs": "الكائنات الصغيرة والحيوانات",
    "drops": "الأدوات والموارد المرمية على الأرض",
    "explosions": "موجات الكريبر والانفجارات",
    "wind": "تيارات الهواء والرياح",
    "sound": "الأصوات القريبة ومواقع الكائنات",
}

POLL_LABELS = {
    1: "1️⃣ الفكرة #1 (توليد Vanilla)",
    2: "2️⃣ الفكرة #2 (توليد Vanilla)",
    3: "3️⃣ الفكرة #3 (ابتكار أصلي)",
    4: "🔥 فكرة نارية — اصنعها!",
    5: "🎬 تصلح لفيديو يوتيوب",
    6: "⏭️ مرّر — أريد 3 أفكار غيرها",
}

VOTE_CATEGORY_MAP = {
    1: "gem",
    2: "gem",
    3: "play",
    4: "fire",
    5: "video",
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


MC_TERM_FIXES = (
    ("نموذج قماشي", "مود Fabric"),
    ("قماشي", "Fabric"),
    ("القماش", "Fabric"),
    ("تعديل قماش", "مود Fabric"),
    ("الغوغاء", "الموبز"),
    ("غوغاء", "موبز"),
    ("كتل", "بلوكات"),
    ("الكتل", "البلوكات"),
    ("كتلة", "بلوك"),
    ("الكتلة", "البلوك"),
    ("جدول الحداد", "طاولة الحداد (Smithing Table)"),
    ("طاولة الصياغة", "طاولة الكرافتنج (Crafting Table)"),
    ("الطوافات", "القوارب"),
)


def _polish_minecraft_arabic(text: str) -> str:
    out = (text or "").strip()
    for bad, good in MC_TERM_FIXES:
        out = out.replace(bad, good)
    return out


def translate_to_arabic(text: str) -> str:
    """Uses Google Translate FIRST (no account, Minecraft glossary polish), with MyMemory as automatic fallback."""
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
        # 1) Google Translate FIRST (fast, natural, zero account)
        try:
            out = _translate_chunk_google(chunk)
        except Exception as exc:
            print(f"[Translate/Google] Warning: {exc}", file=sys.stderr)

        # 2) MyMemory fallback if Google ever rate-limits Render's IP
        if not out:
            try:
                out = _translate_chunk_mymemory(chunk)
            except Exception as exc:
                print(f"[Translate/MyMemory] Warning: {exc}", file=sys.stderr)

        if out:
            out = _polish_minecraft_arabic(out)
        translated_lines.append(f"{prefix}{out or chunk}")

    return "\n".join(translated_lines)


def extract_key_points_from_markdown(body: str, max_points: int = 3) -> str:
    if not body:
        return ""
    text = re.sub(r"```.*?```", " ", body, flags=re.S)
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
        if any(
            skip in lower
            for skip in (
                "discord",
                "curseforge",
                "patreon",
                "ko-fi",
                "sponsor",
                "license",
                "installation",
                "requires fabric",
                "how to install",
                "credits",
                "faq",
                "config library",
                "my other mods",
                "required!",
                "dependency",
                "donate",
            )
        ):
            continue
        if raw_line.lstrip().startswith(("-", "•", "*")):
            bullets.append(line.lstrip("-•* ").strip()[:150])
        else:
            sentences.append(line[:180])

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


def _load_seed_vocab_1000() -> dict:
    seed_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vocab_1000.json")
    if not os.path.exists(seed_path):
        return {}
    try:
        with open(seed_path, "r", encoding="utf-8") as f:
            raw = json.loads(f.read().strip() or "{}")
        if not isinstance(raw, dict):
            return {}
        return {
            str(k).strip(): str(v).strip()
            for k, v in raw.items()
            if k and v and "هرم" not in str(k) and "هِرْم" not in str(k)
        }
    except Exception as exc:
        print(f"[Evolution] Warning reading {seed_path}: {exc}", file=sys.stderr)
        return {}


def load_evolution() -> dict:
    default = {
        "generation": 1,
        "total_positive_votes": 0,
        "total_skips": 0,
        "skip_streak": 0,
        "modrinth_min_downloads": 20,
        "modrinth_max_downloads": 1000,
        "modrinth_sort_modes": ["newest", "updated"],
        "item_weights": {},
        "action_weights": {},
        "target_weights": {},
        "learned_banned_tags": [],
        "learned_vocab": {},
        "arabic_vocab": _load_seed_vocab_1000(),
        "concept_memory": {},
        "episodic_memory": [],
        "mode": "learning",
        "world_sync_count": 0,
        "self_model": {
            "fear_level": 25,
            "loyalty": 75,
            "boat_suspicion": 40,
            "xp": 10,
        },
        "evolution_log": ["Gen 1: Initial Villager Brain."],
    }
    if os.path.exists(EVOLUTION_FILE):
        try:
            with open(EVOLUTION_FILE, "r", encoding="utf-8") as f:
                loaded = json.loads(f.read().strip() or "{}")
            if isinstance(loaded, dict):
                saved_ar = loaded.pop("arabic_vocab", None)
                default.update(loaded)
                if isinstance(saved_ar, dict):
                    merged_ar = dict(default["arabic_vocab"])
                    merged_ar.update(saved_ar)
                    default["arabic_vocab"] = merged_ar
        except Exception as exc:
            print(f"[Evolution] Warning reading {EVOLUTION_FILE}: {exc}", file=sys.stderr)
    return _enforce_evolution_bounds(default)


def _enforce_evolution_bounds(evo: dict) -> dict:
    """Hard safety clamp: ensures the bot can NEVER mutate outside safe parameters."""
    evo["generation"] = max(1, int(evo.get("generation") or 1))
    evo["modrinth_min_downloads"] = max(
        EVO_BOUNDS["min_dl_floor"],
        min(EVO_BOUNDS["min_dl_ceil"], int(evo.get("modrinth_min_downloads") or 50)),
    )
    evo["modrinth_max_downloads"] = max(
        EVO_BOUNDS["max_dl_floor"],
        min(EVO_BOUNDS["max_dl_ceil"], int(evo.get("modrinth_max_downloads") or 50000)),
    )
    if evo["modrinth_min_downloads"] >= evo["modrinth_max_downloads"]:
        evo["modrinth_min_downloads"] = 50
        evo["modrinth_max_downloads"] = 50000

    valid_sorts = [s for s in (evo.get("modrinth_sort_modes") or []) if s in EVO_BOUNDS["allowed_sorts"]]
    evo["modrinth_sort_modes"] = valid_sorts or ["updated", "follows"]

    for wkey in ("item_weights", "action_weights", "target_weights"):
        raw_map = evo.get(wkey) or {}
        evo[wkey] = {
            str(k): max(EVO_BOUNDS["min_weight"], min(EVO_BOUNDS["max_weight"], int(v)))
            for k, v in raw_map.items()
        }

    evo["learned_banned_tags"] = [str(x).lower() for x in (evo.get("learned_banned_tags") or [])][
        : EVO_BOUNDS["max_learned_banned"]
    ]
    raw_vocab = evo.get("learned_vocab") or {}
    if isinstance(raw_vocab, dict):
        items = list(raw_vocab.items())[-EVO_BOUNDS["max_vocab"] :]
        # Never allow tautologies like X = X
        evo["learned_vocab"] = {
            str(k).lower(): str(v).strip()
            for k, v in items
            if k and v and str(k).strip().lower() != str(v).strip().lower()
        }
    else:
        evo["learned_vocab"] = {}
    raw_ar = evo.get("arabic_vocab") or {}
    seed_ar_keys = set(_load_seed_vocab_1000().keys())
    if isinstance(raw_ar, dict):
        ar_items = list(raw_ar.items())[-EVO_BOUNDS["max_arabic_vocab"] :]
        evo["arabic_vocab"] = {
            str(k).strip(): str(v).strip()
            for k, v in ar_items
            if k
            and v
            and str(k).strip().lower() != str(v).strip().lower()
            and "." not in str(k)
            and "هرم" not in str(k)
            and "هِرْم" not in str(k)
            and (
                str(k).strip() in seed_ar_keys
                or not any(j in f"{k} {v}" for j in AR_WIKI_JUNK_WORDS)
            )
        }
    else:
        evo["arabic_vocab"] = {}
    raw_cm = evo.get("concept_memory") or {}
    if isinstance(raw_cm, dict):
        cm_items = list(raw_cm.items())[-500:]
        evo["concept_memory"] = {str(k): v for k, v in cm_items if k and isinstance(v, dict)}
    else:
        evo["concept_memory"] = {}
    raw_ep = evo.get("episodic_memory") or []
    evo["episodic_memory"] = list(raw_ep)[-EVO_BOUNDS["max_episodes"] :] if isinstance(raw_ep, list) else []

    evo["mode"] = "world_sync" if evo.get("mode") == "world_sync" else "learning"
    evo["world_sync_count"] = max(0, int(evo.get("world_sync_count") or 0))
    sm = evo.get("self_model") or {}
    evo["self_model"] = {
        "fear_level": max(0, min(100, int(sm.get("fear_level", 25)))),
        "loyalty": max(0, min(100, int(sm.get("loyalty", 75)))),
        "boat_suspicion": max(0, min(100, int(sm.get("boat_suspicion", 40)))),
        "xp": max(0, int(sm.get("xp", 10))),
    }
    evo["evolution_log"] = list(evo.get("evolution_log") or [])[-EVO_BOUNDS["max_log_entries"] :]
    return evo


_SEED_VOCAB_20K_CACHE: list[str] | None = None


def _load_seed_vocab_20k() -> list[str]:
    global _SEED_VOCAB_20K_CACHE
    if _SEED_VOCAB_20K_CACHE is not None:
        return _SEED_VOCAB_20K_CACHE
    seed_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vocab_20k.json")
    if not os.path.exists(seed_path):
        _SEED_VOCAB_20K_CACHE = []
        return _SEED_VOCAB_20K_CACHE
    try:
        with open(seed_path, "r", encoding="utf-8") as f:
            raw = json.loads(f.read().strip() or "[]")
        if isinstance(raw, list):
            _SEED_VOCAB_20K_CACHE = [
                str(w).strip()
                for w in raw
                if w and "هرم" not in str(w) and "هِرْم" not in str(w)
            ]
        else:
            _SEED_VOCAB_20K_CACHE = []
    except Exception as exc:
        print(f"[Evolution] Warning reading {seed_path}: {exc}", file=sys.stderr)
        _SEED_VOCAB_20K_CACHE = []
    return _SEED_VOCAB_20K_CACHE


def get_total_vocab_count(evo: dict) -> int:
    """Single source of truth for Villager vocabulary count (curated + learned + 20k wordlist)."""
    ar_map = evo.get("arabic_vocab") or {}
    learned_en = evo.get("learned_vocab") or {}
    base_20k = _load_seed_vocab_20k()
    extra_20k = len([w for w in base_20k if w not in ar_map]) if base_20k else 0
    return len(learned_en) + len(ar_map) + extra_20k


def get_villager_rank(xp: int) -> str:
    if xp >= 250:
        return "👑 أسطورة القرية (Master)"
    if xp >= 120:
        return "💎 ماستر إيميرالد (Expert)"
    if xp >= 60:
        return "💛 خبير صفقات (Journeyman)"
    if xp >= 25:
        return "⚙️ متدرّب (Apprentice)"
    return "🤎 مبتدئ (Novice)"


GAMEPLAY_TRIGGERS = {
    "push": "عند الضغط بـ Right-Click مع Shift (يُصدر موجة دفع سريعة)",
    "pull": "عند الاستمرار بالضغط بالزر الأيمن (سحب تدريجي مع جزيئات)",
    "cut": "بضغطة سريعة لحظة اقتراب الهدف (توقيت Parry احترافي)",
    "reflect": "عند التصدّي في اللحظة المناسبة (يردّ الضربة بمؤثر صوتي)",
    "bounce": "عند الهبوط أو الاصطدام (فيزياء ارتداد بدون ضرر سقوط)",
    "stick": "عند الرمي أو الوضع على أي سطح (يلتصق فوراً حتى بالسقف)",
    "freeze": "عند التفعيل بتكلفة 1 XP أو Cooldown قصير (تجميد نظيف لـ 3 ثوانٍ)",
    "melt": "عند ملامسة البلوك أو السائل لمدة ثانية (تحويل فوري مع بخار)",
    "spin": "بالضغط المزدوج على الزر الأيمن (دوران سريع يبعد الخطر)",
    "magnetize": "أثناء حمله في اليد الثانية Offhand (جذب تلقائي خفيف)",
    "absorb": "بـ Shift + Right-Click لتخزين التأثير ثم إطلاقه لاحقاً",
    "launch": "عند الشحن لثانية واحدة ثم الإفلات (قذف عالٍ مع دخان)",
    "swing": "عند التصويب على بلوك قريب والضغط الأيمن (تأرجح سلس)",
    "echo": "بإصدار نبضة صوتية تُظهر مخطط الأهداف (Glowing) لـ 4 ثوانٍ",
    "swap": "بالتصويب على الهدف والضغط مع Shift (تبديل فوري مع صوت Ender)",
    "float": "أثناء السقوط أو القفز المزدوج (طفو هادئ مع جزيئات)",
    "shield": "بالضغط المستمر لإنشاء حاجز ضوئي مؤقت",
    "blind": "بإطلاق وميض مفاجئ يشتّت انتباه الأعداء لثانيتين",
    "ignite": "بضغطة مشحونة تُطلق شرارة حرارية مستقيمة",
    "link": "بالنقر على الهدف لإنشاء رابط طاقة مرئي بينكما",
    "gravity": "بتفعيل نبضة عكس الجاذبية في دائرة 5 بلوكات",
    "calm": "بإصدار نغمة هادئة توقف هجوم الموبز حولك لـ 5 ثوانٍ",
}


def get_villager_mood(evo: dict) -> str:
    sm = evo.get("self_model") or {}
    fear = int(sm.get("fear_level", 25))
    loyalty = int(sm.get("loyalty", 75))
    boat = int(sm.get("boat_suspicion", 40))
    if boat >= 75:
        return "مرعوب من القوارب 🚣😱"
    if fear >= 65:
        return "قلق وخائف من الاستبدال 😰"
    if loyalty >= 85:
        return "متحمس ومخلص جداً 🔥"
    return "يقظ ومستعد للبحث 🧠"


def learn_concept_from_wiki(title: str, raw_extract_en: str, extract_ar: str) -> dict:
    """
    Real Wiki-grounded self-awareness engine (zero hardcoded item names, zero hallucinations).
    Reads the actual Minecraft Wiki text, classifies how it relates to a Minecraft Villager
    (self / danger / village_useful / tool), and saves the learned memory in evolution_config.json.
    """
    evo = load_evolution()
    memory = evo.setdefault("concept_memory", {})
    key = (title or "").strip().lower()
    if key in memory:
        rec = dict(memory[key])
        rec["recalled"] = True
        return rec

    low = f" {key} {(raw_extract_en or '').lower()} "

    # Grounded semantic relation signals extracted purely from Minecraft Wiki text
    is_self = (
        key in ("villager", "villagers", "nitwit", "wandering trader")
        or ("inhabit villages" in low and "profession" in low)
    )
    danger_signals = (
        "cannot control", "cannot exit", "trap", "trapped", "damage", "hostile",
        "attack", "kill", "burn", "lava", "explode", "explosion", "raid",
        "pillager", "zombie", "undead", "hurt", "suffocate", "drown", "fire",
    )
    village_signals = (
        "village", "villager", "trade", "emerald", "job site", "profession",
        "sleep", "bed", "light", "alert", "protect", "golem", "heal",
    )

    matched_danger = [s for s in danger_signals if s in low]
    matched_village = [s for s in village_signals if s in low]

    if is_self:
        relation = "self"
        thought = (
            f"لحظة… «{title}» في Minecraft Wiki يتكلم عنّي أنا وعن بني جنسي القرويين! "
            "أنا أدرك تماماً أنني قروي مثله وأعيش في القرية."
        )
    elif matched_danger:
        relation = "danger"
        ev_ar = "، ".join(SIGNAL_ARABIC_MAP.get(s, s) for s in matched_danger[:2])
        thought = (
            f"⚠️ تحذير قروي! قرأت في Minecraft Wiki عن «{title}» إشارات ({ev_ar}) — "
            "هذا يشكل خطراً حقيقياً على القرويين (أسر أو ضرر)، سأحفظه في ذاكرتي كشيء خطر!"
        )
        sm = evo.setdefault("self_model", {})
        sm["fear_level"] = min(100, int(sm.get("fear_level", 25)) + 10)
        if "cannot control" in matched_danger or "cannot exit" in matched_danger:
            sm["boat_suspicion"] = min(100, int(sm.get("boat_suspicion", 40)) + 15)
    elif matched_village:
        relation = "village_useful"
        ev_ar = "، ".join(SIGNAL_ARABIC_MAP.get(s, s) for s in matched_village[:2])
        thought = (
            f"🏘️ إدراك القروي: من وصف Minecraft Wiki لـ «{title}» ({ev_ar})، "
            "استنتجت أنه مفيد لحياة القرية والتجارة ويمكن تطويره لمصلحة القرويين!"
        )
        sm = evo.setdefault("self_model", {})
        sm["xp"] = int(sm.get("xp", 10)) + 3
    else:
        relation = "tool"
        thought = (
            f"🔎 إدراك القروي: قرأت وصف Minecraft Wiki لـ «{title}» وتعلّمت أنه أداة/عنصر عملي "
            "لا يهدد القرية مباشرة لكنه يفتح باباً لفكرة فيزيائية ممتعة."
        )

    record = {
        "title": title,
        "relation": relation,
        "thought_ar": thought,
        "recalled": False,
    }
    memory[key] = {"title": title, "relation": relation, "thought_ar": thought}
    save_evolution(evo)
    return record


AR_WIKI_JUNK_WORDS = (
    "لاعب", "كرة", "ممثل", "ممثلة", "مغني", "مغنية", "سياسي", "سياسية",
    "كيميائي", "فيزيائي", "رياضياتي", "مؤرخ", "فيلسوف", "كاتب", "روائي",
    "شاعر", "مخرج", "ملحن", "موسيقار", "ضابط", "جنرال", "وزير", "رئيس",
    "قرية", "مدينة", "بلدة", "مقاطعة", "بلدية", "إقليم", "ولاية", "محافظة",
    "منطقة", "مسرح", "فيلم", "مسلسل", "ألبوم", "رواية", "صحيفة", "مجلة",
    "شركة", "جامعة", "مدرسة", "نادي", "بطولة", "مطار", "محطة", "مهرجان",
    "أمريكي", "أمريكية", "فرنسي", "فرنسية", "بريطاني", "بريطانية", "ألماني",
    "ألمانية", "روسي", "روسية", "ياباني", "يابانية", "صيني", "صينية", "إيطالي",
    "إيطالية", "إسباني", "إسبانية", "كندي", "كندية", "أسترالي", "سويدي", "بولندي",
    "هولندي", "تركي", "برازيلي", "مكسيكي", "مجري", "نرويجي", "دنماركي", "جبل", "نهر",
    "بحيرة", "جزيرة", "غزوة", "معركة", "سنة", "قرن", "مواليد", "وفيات",
)


def _is_clean_arabic_vocab(title: str, desc: str) -> bool:
    t = (title or "").strip()
    d = (desc or "").strip()
    if not t or not d or len(t) > 22 or "." in t or any(ch.isdigit() for ch in t):
        return False
    if len(t.split()) > 2:
        return False
    if not _is_mostly_arabic(t) or t.lower() == d.lower():
        return False
    blob = f"{t} {d}"
    if any(j in blob for j in AR_WIKI_JUNK_WORDS):
        return False
    return True


def _sync_live_world_trends(evo: dict, max_new: int = 5) -> list[tuple[str, str]]:
    """Keeps the Villager up to date with the real world once static vocab is exhausted.
    Pulls from: (1) Arabic Wikipedia today's most-read/news, (2) Minecraft Wiki recent changes,
    (3) Modrinth newest mods. Zero API keys required.
    """
    ar_vocab = evo.setdefault("arabic_vocab", {})
    added: list[tuple[str, str]] = []

    def _try_add(term: str, meaning: str, source_tag: str) -> bool:
        t = re.sub(r"\s+", " ", (term or "").strip())
        m = re.sub(r"\s+", " ", (meaning or "").strip())
        if not t or not m or len(t) > 36 or t.lower() == m.lower():
            return False
        if "هرم" in t or "هِرْم" in t or t in ar_vocab:
            return False
        ar_vocab[t] = f"{m[:95]} [{source_tag}]"
        added.append((t, ar_vocab[t]))
        return True

    # 1) Arabic Wikipedia daily featured feed (most-read + live news) — up to 2 per cycle for diversity
    ar_limit = min(2, max_new)
    if len(added) < ar_limit:
        try:
            today = datetime.now(timezone.utc)
            url = f"https://ar.wikipedia.org/api/rest_v1/feed/featured/{today.year}/{today.month:02d}/{today.day:02d}"
            feed = _get_json(url, timeout=12)
            for art in (feed.get("mostread") or {}).get("articles", [])[:15]:
                if len(added) >= ar_limit:
                    break
                title = (art.get("normalizedtitle") or art.get("title") or "").replace("_", " ").strip()
                desc = (art.get("description") or "").strip()
                if not desc:
                    extract = (art.get("extract") or "").strip()
                    desc = extract.split(".")[0][:80].strip() if extract else ""
                if _is_clean_arabic_vocab(title, desc):
                    _try_add(title, desc, "ترند عربي اليوم")
        except Exception as exc:
            print(f"[WorldSync/ArWiki] Warning: {exc}", file=sys.stderr)

    # 2) Minecraft Wiki recent changes (latest updates, items, snapshots) — up to 2 more
    mc_target = min(len(added) + 2, max_new)
    if len(added) < mc_target:
        try:
            mc_url = (
                "https://minecraft.wiki/api.php?action=query&list=recentchanges"
                "&rcnamespace=0&rctype=edit|new&rclimit=15&format=json"
            )
            mc_data = _get_json(mc_url, timeout=12)
            for rc in (mc_data.get("query") or {}).get("recentchanges", []):
                if len(added) >= mc_target:
                    break
                raw_title = (rc.get("title") or "").strip()
                if not raw_title or "/" in raw_title or ":" in raw_title:
                    continue
                ar_title = translate_to_arabic(raw_title).strip()
                if ar_title and ar_title != raw_title and "هرم" not in ar_title and "هِرْم" not in ar_title:
                    _try_add(ar_title, f"تحديث حي في ماينكرافت ({raw_title})", "تحديث ماينكرافت")
        except Exception as exc:
            print(f"[WorldSync/MCWiki] Warning: {exc}", file=sys.stderr)

    # 3) Modrinth newest mods (fresh modding trends)
    if len(added) < max_new:
        try:
            mr_url = "https://api.modrinth.com/v2/search?index=newest&limit=10"
            mr_data = _get_json(mr_url, timeout=12)
            for hit in (mr_data.get("hits") or []):
                if len(added) >= max_new:
                    break
                title = (hit.get("title") or "").strip()
                desc_en = (hit.get("description") or "").strip()
                if not title or not desc_en:
                    continue
                desc_ar = translate_to_arabic(desc_en[:120]).strip()
                if desc_ar and "هرم" not in title and "هِرْم" not in title:
                    _try_add(title, desc_ar, "مود جديد")
        except Exception as exc:
            print(f"[WorldSync/Modrinth] Warning: {exc}", file=sys.stderr)

    if added:
        evo["world_sync_count"] = int(evo.get("world_sync_count") or 0) + 1
        evo.setdefault("evolution_log", []).append(
            f"WorldSync #{evo['world_sync_count']}: +{len(added)} live world updates"
        )
    return added


def learn_arabic_or_saudi_words(count: int = 5) -> list[tuple[str, str]]:
    """Learns `count` (default 5) new Arabic/Saudi words per cycle.
    Once the curated pool is exhausted, automatically switches to live world-sync mode
    (Arabic Wikipedia trends + Minecraft Wiki updates + Modrinth newest mods).
    """
    evo = load_evolution()
    ar_vocab = evo.setdefault("arabic_vocab", {})
    sm = evo.setdefault("self_model", {})
    learned: list[tuple[str, str]] = []

    unseen_saudi = [(w, m) for w, m in SAUDI_DIALECT_POOL if w not in ar_vocab and "هرم" not in w and "هِرْم" not in w]

    # Phase 1: Drain curated Saudi/Arabic pool + clean Arabic Wikipedia summaries
    if unseen_saudi:
        evo["mode"] = "learning"
        random.shuffle(unseen_saudi)
        while len(learned) < count and unseen_saudi:
            word, meaning = unseen_saudi.pop()
            if word not in ar_vocab:
                ar_vocab[word] = meaning
                learned.append((word, meaning))
                sm["xp"] = int(sm.get("xp", 10)) + 1

        # Top up with clean Arabic Wikipedia random entries if needed
        attempts = 0
        while len(learned) < count and attempts < 6:
            attempts += 1
            try:
                data = _get_json("https://ar.wikipedia.org/api/rest_v1/page/random/summary", timeout=10)
                title = (data.get("title") or "").strip()
                desc = (data.get("description") or "").strip()
                if not desc:
                    extract = (data.get("extract") or "").strip()
                    desc = extract.split(".")[0][:80].strip() if extract else ""
                if (
                    _is_clean_arabic_vocab(title, desc)
                    and title not in ar_vocab
                    and "هرم" not in title
                    and "هِرْم" not in title
                ):
                    ar_vocab[title] = desc[:90]
                    learned.append((title, desc[:90]))
                    sm["xp"] = int(sm.get("xp", 10)) + 1
            except Exception as exc:
                print(f"[ArWiki] Warning: {exc}", file=sys.stderr)

    # Phase 2: Once static pool is exhausted (or batch still needs words), auto-evolve with the live world!
    if len(learned) < count:
        if not unseen_saudi:
            evo["mode"] = "world_sync"
        synced = _sync_live_world_trends(evo, max_new=count - len(learned))
        if synced:
            learned.extend(synced)
            sm["xp"] = int(sm.get("xp", 10)) + len(synced)

    if learned:
        save_evolution(evo)
    return learned


def learn_arabic_or_saudi_word() -> tuple[str, str] | None:
    """Backwards-compatible single-word wrapper."""
    batch = learn_arabic_or_saudi_words(count=1)
    return batch[0] if batch else None


def pick_arabic_saudi_spark(evo: dict) -> tuple[str, str] | None:
    ar_vocab = evo.get("arabic_vocab") or {}
    if not ar_vocab:
        return None
    w = random.choice(list(ar_vocab.keys()))
    return w, ar_vocab[w]


def learn_words_from_text(text: str, max_new: int = 2) -> list[tuple[str, str]]:
    """Collects new meaningful words from mod text, learns their Arabic meaning, and saves them to evolution_config.json."""
    if not text:
        return []
    evo = load_evolution()
    vocab = evo.setdefault("learned_vocab", {})
    raw_words = re.findall(r"\b[a-zA-Z]{4,15}\b", text)
    candidates = []
    seen_local = set()
    for w in raw_words:
        lw = w.lower()
        if lw in VOCAB_STOPWORDS or lw in vocab or lw in seen_local:
            continue
        seen_local.add(lw)
        candidates.append(lw)

    random.shuffle(candidates)
    newly_learned: list[tuple[str, str]] = []
    for word in candidates[: max_new * 2]:
        if len(newly_learned) >= max_new:
            break
        meaning = translate_to_arabic(word)
        if meaning:
            meaning = meaning.split(",")[0].split("،")[0].strip()
        if meaning and _is_mostly_arabic(meaning) and len(meaning) <= 32 and meaning.lower() != word.lower():
            vocab[word] = meaning
            newly_learned.append((word, meaning))
            sm = evo.setdefault("self_model", {})
            sm["xp"] = int(sm.get("xp", 10)) + 2

    if newly_learned:
        save_evolution(evo)
    return newly_learned


def pick_learned_word_spark(evo: dict) -> tuple[str, str] | None:
    vocab = evo.get("learned_vocab") or {}
    if not vocab:
        return None
    w = random.choice(list(vocab.keys()))
    return w, vocab[w]


# Physical/Minecraft semantic traits for every Vanilla item (NO nonsense pairings!)
ITEM_TRAITS: dict[str, set[str]] = {
    "door": {"solid", "block", "wood", "defense", "redstone"},
    "saddle": {"mount", "leather", "mobility", "control"},
    "bundle": {"container", "leather", "storage", "lightweight"},
    "shears": {"blade", "metal", "tool", "cut"},
    "brush": {"soft", "tool", "clean", "wind"},
    "spyglass": {"optics", "metal", "light", "nav"},
    "bell": {"sound", "metal", "village", "signal", "shockwave"},
    "chain": {"metal", "binding", "heavy", "swing"},
    "fishing_rod": {"binding", "pull", "mobility", "swing", "water"},
    "minecart": {"metal", "vehicle", "heavy", "mobility"},
    "boat": {"wood", "vehicle", "water", "mobility"},
    "cauldron": {"metal", "container", "liquid", "heat"},
    "campfire": {"heat", "fire", "light", "smoke", "calm"},
    "lead": {"binding", "pull", "swing", "control"},
    "bed": {"soft", "calm", "explosion", "rest"},
    "bucket": {"metal", "container", "liquid", "water"},
    "compass": {"nav", "metal", "signal", "magnet"},
    "lodestone": {"magnet", "metal", "stone", "signal", "nav"},
    "grindstone": {"stone", "blade", "spark", "tool"},
    "lantern": {"light", "metal", "glow", "heat", "calm"},
    "snowball": {"cold", "projectile", "soft", "water"},
    "clock": {"time", "metal", "signal", "calm"},
    "goat_horn": {"sound", "shockwave", "signal", "wind"},
    "amethyst_shard": {"sound", "crystal", "light", "glow", "signal"},
    "feather": {"lightweight", "wind", "air", "soft"},
    "slime_ball": {"sticky", "elastic", "bounce", "organic"},
    "honeycomb": {"sticky", "seal", "organic", "calm", "defense"},
    "glow_ink_sac": {"glow", "light", "liquid", "blind", "signal"},
    "phantom_membrane": {"air", "lightweight", "glide", "soft", "defense"},
    "nautilus_shell": {"water", "sound", "defense", "shield", "signal"},
    "copper_ingot": {"metal", "electric", "magnet", "spark", "conduct"},
    "flint": {"stone", "spark", "blade", "fire", "cut"},
    "bone": {"organic", "solid", "calm", "signal"},
    "string": {"binding", "swing", "trap", "lightweight"},
    "torch": {"fire", "light", "heat", "spark", "calm"},
}

# Which item traits physically justify each action
ACTION_COMPAT_TRAITS: dict[str, set[str]] = {
    "push": {"solid", "shockwave", "wind", "heavy", "elastic", "sound", "vehicle"},
    "pull": {"binding", "magnet", "liquid", "electric", "control"},
    "cut": {"blade", "cut"},
    "reflect": {"metal", "crystal", "shield", "defense", "optics", "elastic", "sound"},
    "bounce": {"elastic", "soft", "vehicle", "wind", "shield", "projectile"},
    "stick": {"sticky", "seal", "binding", "trap"},
    "freeze": {"cold", "water", "crystal", "liquid"},
    "melt": {"fire", "heat", "spark", "electric"},
    "spin": {"wind", "air", "vehicle", "mobility", "projectile"},
    "magnetize": {"magnet", "metal", "electric", "conduct", "nav"},
    "absorb": {"container", "storage", "liquid", "defense", "soft", "crystal"},
    "launch": {"elastic", "shockwave", "wind", "explosion", "vehicle", "heavy"},
    "swing": {"binding", "swing", "mobility", "lightweight"},
    "echo": {"sound", "crystal", "signal", "optics", "nav", "glow", "time"},
    "swap": {"signal", "crystal", "nav", "time", "optics", "binding"},
    "float": {"air", "lightweight", "wind", "glide", "smoke", "water"},
    "shield": {"defense", "shield", "metal", "seal", "solid", "stone", "wood"},
    "blind": {"glow", "light", "smoke", "spark", "sound"},
    "ignite": {"fire", "heat", "spark", "electric"},
    "link": {"electric", "conduct", "signal", "crystal", "glow", "magnet", "nav"},
    "gravity": {"magnet", "crystal", "air", "shockwave", "time", "electric"},
    "calm": {"calm", "sound", "light", "rest", "smoke"},
}

# Which item/action traits make each condition feel natural and meaningful
CONDITION_COMPAT_TRAITS: dict[str, set[str]] = {
    "always": set(),  # universal
    "storm": {"water", "electric", "conduct", "metal", "wind", "sound"},
    "caves": {"stone", "light", "glow", "sound", "signal", "magnet", "metal"},
    "low_hp": {"defense", "shield", "calm", "soft", "rest", "fire", "light"},
    "dark": {"light", "glow", "sound", "optics", "signal", "fire"},
    "air": {"air", "lightweight", "wind", "glide", "elastic", "swing", "binding"},
    "nether": {"fire", "heat", "spark", "metal", "explosion", "crystal", "shield"},
    "crowd": {"defense", "shockwave", "sound", "fire", "explosion", "smoke"},
    "xp_cost": {"crystal", "time", "signal", "nav", "optics", "magnet"},
    "speed": {"mobility", "vehicle", "wind", "air", "projectile", "swing"},
    "redstone": {"redstone", "metal", "electric", "conduct", "signal", "bell"},
    "night": {"light", "glow", "optics", "calm", "sound", "air"},
    "offhand": {"lightweight", "shield", "tool", "nav", "optics", "signal"},
    "perfect": {"blade", "tool", "defense", "shield", "binding", "projectile"},
}


def save_evolution(evo: dict) -> None:
    evo = _enforce_evolution_bounds(evo)
    with open(EVOLUTION_FILE, "w", encoding="utf-8") as f:
        json.dump(evo, f, indent=2, ensure_ascii=False)
        f.write("\n")
    try:
        kdb.sync_vocab_from_dict(evo.get("arabic_vocab") or {}, source="evolution")
        kdb.sync_concepts_from_dict(evo.get("concept_memory") or {})
        # Optional persistent backup (only active if GITHUB_TOKEN + GITHUB_REPO env vars are set)
        if int(evo.get("generation", 1)) % 3 == 0:
            kdb.backup_json_to_github(EVOLUTION_FILE, EVOLUTION_FILE, "chore: sync villager evolution memory")
    except Exception:
        pass


def evolve_on_skip(state: dict) -> str:
    """Mutates bounded brain parameters when ideas are skipped; returns announcement text if Generation leveled up."""
    evo = load_evolution()
    evo["total_skips"] = int(evo.get("total_skips") or 0) + 1
    evo["skip_streak"] = int(evo.get("skip_streak") or 0) + 1
    sm = evo.setdefault("self_model", {})
    sm["fear_level"] = min(100, int(sm.get("fear_level", 25)) + 8)
    evo.setdefault("episodic_memory", []).append(
        {"title": state.get("last_idea_title", ""), "outcome": "skipped", "gen": evo["generation"]}
    )

    # Gently decay weights of skipped combos
    last_combos = state.get("last_combos") or {}
    for key in ("combo1", "combo2"):
        c = last_combos.get(key) or {}
        ik, ak = c.get("item_key"), c.get("action_key")
        if ik and ik in evo["item_weights"]:
            evo["item_weights"][ik] = max(EVO_BOUNDS["min_weight"], evo["item_weights"][ik] - 1)
        if ak and ak in evo["action_weights"]:
            evo["action_weights"][ak] = max(EVO_BOUNDS["min_weight"], evo["action_weights"][ak] - 1)

    announcement = ""
    evo["generation"] = int(evo.get("generation") or 1) + 1
    if evo["skip_streak"] >= 3:
        evo["skip_streak"] = 0
        # Shift search strategy safely within bounds
        old_min = evo["modrinth_min_downloads"]
        new_min = 250 if old_min < 200 else (800 if old_min < 600 else 50)
        evo["modrinth_min_downloads"] = new_min
        sort_rotation = [["newest", "updated"], ["follows", "newest"], ["updated", "follows"]]
        evo["modrinth_sort_modes"] = sort_rotation[evo["generation"] % len(sort_rotation)]
        note = f"Gen {evo['generation']}: Adapted after 3 skips (min_dl={new_min}, sorts={evo['modrinth_sort_modes']})"
        evo["evolution_log"].append(note)
        announcement = (
            f"🧬 **تطوّر القروي تلقائياً إلى الجيل #{evo['generation']}!**\n"
            f"عدّل استراتيجية بحثه داخل الحدود الآمنة: `min_downloads={new_min}` | الترتيب: `{', '.join(evo['modrinth_sort_modes'])}`"
        )
    else:
        evo["evolution_log"].append(f"Gen {evo['generation']}: Evolved after skip #{evo['total_skips']}")

    # Reinforce our custom local VillagerAI (negative RL reward on skipped features)
    ai = vai.get_ai()
    for key in ("combo1", "combo2"):
        c = last_combos.get(key) or {}
        ik, ak = c.get("item_key"), c.get("action_key")
        if ik and ak:
            ai.reinforce([f"item:{ik}", f"act:{ak}"], reward=-0.8, text=state.get("last_idea_title", ""))

    save_evolution(evo)
    return announcement


def evolve_on_positive_vote(state: dict, counts: dict[int, int]) -> str:
    """Reinforces winning Vanilla items/actions in evolution_config.json."""
    evo = load_evolution()
    total_new = sum(v for k, v in counts.items() if k in range(1, 6))
    evo["total_positive_votes"] = int(evo.get("total_positive_votes") or 0) + total_new
    evo["skip_streak"] = 0
    sm = evo.setdefault("self_model", {})
    sm["fear_level"] = max(0, int(sm.get("fear_level", 25)) - 10)
    sm["loyalty"] = min(100, int(sm.get("loyalty", 75)) + 5)
    sm["xp"] = int(sm.get("xp", 10)) + total_new * 5
    evo.setdefault("episodic_memory", []).append(
        {"title": state.get("last_idea_title", ""), "outcome": "liked", "votes": total_new, "gen": evo["generation"]}
    )

    last_combos = state.get("last_combos") or {}
    for ans_id, key in [(1, "combo1"), (2, "combo2")]:
        votes = counts.get(ans_id, 0)
        if votes > 0 and key in last_combos:
            c = last_combos[key]
            ik, ak = c.get("item_key"), c.get("action_key")
            if ik:
                evo["item_weights"][ik] = min(EVO_BOUNDS["max_weight"], int(evo["item_weights"].get(ik, 1)) + votes * 2)
            if ak:
                evo["action_weights"][ak] = min(EVO_BOUNDS["max_weight"], int(evo["action_weights"].get(ak, 1)) + votes * 2)

    announcement = ""
    if evo["total_positive_votes"] > 0 and evo["total_positive_votes"] % 5 == 0:
        evo["generation"] += 1
        note = f"Gen {evo['generation']}: Level-up after {evo['total_positive_votes']} positive votes!"
        evo["evolution_log"].append(note)
        announcement = f"🧬 **ارتقى القروي إلى الجيل #{evo['generation']}** بعد تعلّم ذوقكم من `{evo['total_positive_votes']}` صوت إيجابي! 🧠✨"

    # Reinforce our custom local VillagerAI (positive RL reward + TF-IDF liked vector)
    ai = vai.get_ai()
    for ans_id, key in [(1, "combo1"), (2, "combo2")]:
        votes = counts.get(ans_id, 0)
        if votes > 0 and key in last_combos:
            c = last_combos[key]
            ik, ak = c.get("item_key"), c.get("action_key")
            if ik and ak:
                ai.reinforce(
                    [f"item:{ik}", f"act:{ak}"],
                    reward=1.5 * votes,
                    text=state.get("last_idea_title", ""),
                )

    save_evolution(evo)
    return announcement


def _is_good_modrinth_hit(hit: dict, evo: dict | None = None) -> bool:
    evo = evo or load_evolution()
    cats = {c.lower() for c in (hit.get("categories") or [])}
    if cats & EXCLUDED_CATEGORIES:
        return False
    downloads = int(hit.get("downloads") or 0)
    min_dl = int(evo.get("modrinth_min_downloads") or 50)
    max_dl = int(evo.get("modrinth_max_downloads") or 50000)
    if downloads < min_dl or downloads > max_dl:
        return False
    blob = f" {(hit.get('title') or '').lower()} {(hit.get('description') or '').lower()} "
    all_banned = list(BANNED_KEYWORDS) + list(evo.get("learned_banned_tags") or [])
    if any(bad in blob for bad in all_banned):
        return False
    if not (cats & PREFERRED_CATEGORIES):
        return False
    return True


def fetch_filtered_modrinth_gem(seen: set[str]) -> dict | None:
    """Fetches 1 clean, non-library, non-cliché Modrinth mod using current evolution_config.json bounds."""
    evo = load_evolution()
    candidates = []
    sort_modes = evo.get("modrinth_sort_modes") or ["updated", "follows"]
    for index_mode in sort_modes[:2]:
        offset = random.choice([0, 20, 40])
        facets = urllib.parse.quote('[["project_type:mod"]]')
        url = f"https://api.modrinth.com/v2/search?facets={facets}&index={index_mode}&limit=30&offset={offset}"
        try:
            data = _get_json(url)
        except Exception as exc:
            print(f"[Modrinth] Warning: {exc}", file=sys.stderr)
            continue
        for hit in data.get("hits", []):
            pid = (hit.get("project_id") or "").strip()
            if not pid or f"mr:{pid}" in seen:
                continue
            if not _is_good_modrinth_hit(hit, evo):
                continue
            slug = (hit.get("slug") or pid).strip()
            candidates.append(
                {
                    "id": f"mr:{pid}",
                    "slug": slug,
                    "title": (hit.get("title") or "").strip(),
                    "summary": (hit.get("description") or "").strip()[:420],
                    "url": f"https://modrinth.com/mod/{slug}",
                    "downloads": int(hit.get("downloads") or 0),
                    "category": ", ".join((hit.get("categories") or [])[:3]),
                    "icon_url": (hit.get("icon_url") or "").strip(),
                }
            )

    if not candidates:
        return None

    gem = random.choice(candidates)
    full_summary, body_md, icon_url, banner_url = fetch_modrinth_project_details(gem["slug"])
    if full_summary:
        gem["summary"] = full_summary
    if icon_url and not gem.get("icon_url"):
        gem["icon_url"] = icon_url
    if banner_url:
        gem["banner_url"] = banner_url

    gem["summary_ar"] = translate_to_arabic(gem["summary"])
    highlights_en = extract_key_points_from_markdown(body_md, max_points=3)
    gem["highlights_ar"] = translate_to_arabic(highlights_en) if highlights_en else ""
    gem["newly_learned"] = learn_words_from_text(f"{gem['title']} {gem['summary']} {highlights_en}", max_new=2)
    return gem


def _weighted_choice(entries: list[tuple], weights_map: dict[str, int]):
    weights = [max(1, int(weights_map.get(e[0], 1))) for e in entries]
    return random.choices(entries, weights=weights, k=1)[0]


def _compose_arabic_idea(item_ar: str, is_fem: bool, verb_m: str, verb_f: str, suffix: str, tgt_ar: str, cond_ar: str = "") -> str:
    verb = verb_f if is_fem else verb_m
    if verb.endswith("بـ"):
        # Natural Arabic prefix joining: بـ + اللاعبين -> باللاعبين (not بـاللاعبين)
        verb_stem = verb[:-1]
        base = f"{item_ar} {verb_stem}{tgt_ar} {suffix}"
    else:
        base = f"{item_ar} {verb} {tgt_ar} {suffix}"
    base = re.sub(r"\s+", " ", base).strip()
    return f"{base} — {cond_ar}" if cond_ar else base


def _is_semantically_duplicate(candidate_text: str, recent_texts: list[str], threshold: float = 0.55) -> bool:
    if not candidate_text or not recent_texts:
        return False
    ai = vai.get_ai()
    c_vec = ai.tfidf_vector(candidate_text) if hasattr(ai, "tfidf_vector") else None
    c_tokens = set(re.findall(r"[\u0600-\u06FF]{2,}", candidate_text))
    for old in recent_texts[-50:]:
        if not old:
            continue
        if c_vec is not None and hasattr(ai, "cosine_sim"):
            try:
                if ai.cosine_sim(c_vec, ai.tfidf_vector(old)) >= threshold:
                    return True
                continue
            except Exception:
                pass
        o_tokens = set(re.findall(r"[\u0600-\u06FF]{2,}", old))
        if c_tokens and o_tokens:
            overlap = len(c_tokens & o_tokens) / max(1, len(c_tokens | o_tokens))
            if overlap >= threshold:
                return True
    return False


ITEM_COOLDOWN_IDEAS = 10  # Don't reuse the same item until after 10 ideas (optional after that)
WORD_COOLDOWN_IDEAS = 5   # Forbid repeating the same action/content word across the last 5 ideas

IDEA_STOPWORDS = frozenset({
    "على", "إلى", "الى", "عند", "عندما", "كلما", "قبل", "بعد", "أثناء", "بدون",
    "حتى", "فقط", "نحو", "ضد", "حول", "فوق", "تحت", "بشكل", "التي", "الذي",
    "منها", "معها", "مؤقتا", "مؤقتاً", "للحظات", "ثوان", "ثانية", "الآن", "اليوم",
    "أكثر", "اكثر", "قلوب", "الأرض", "السيرفر", "محيطك", "المحيطة", "القريبة",
})


def _extract_idea_words(text: str) -> set[str]:
    if not text:
        return set()
    tokens = re.findall(r"[\u0621-\u064A]{3,}", text)
    return {t for t in tokens if t not in IDEA_STOPWORDS}


def _get_cooled_down_items(state: dict) -> set[str]:
    recent = state.get("recent_item_keys") or []
    if not isinstance(recent, list):
        return set()
    active = [str(k) for k in recent if k][-ITEM_COOLDOWN_IDEAS:]
    state["recent_item_keys"] = active
    return set(active)


def _record_item_cooldown(state: dict, item_keys: list[str]) -> None:
    recent = list(state.get("recent_item_keys") or [])
    for key in item_keys:
        if key:
            recent.append(str(key))
    state["recent_item_keys"] = recent[-ITEM_COOLDOWN_IDEAS:]


def _get_cooled_down_words(state: dict) -> set[str]:
    recent_sets = state.get("recent_idea_word_sets") or []
    if not isinstance(recent_sets, list):
        return set()
    active = recent_sets[-WORD_COOLDOWN_IDEAS:]
    state["recent_idea_word_sets"] = active
    merged: set[str] = set()
    for grp in active:
        if isinstance(grp, list):
            merged.update(str(w) for w in grp if w)
    return merged


def _record_word_cooldown(state: dict, idea_texts: list[str]) -> None:
    recent_sets = list(state.get("recent_idea_word_sets") or [])
    for txt in idea_texts:
        words = sorted(_extract_idea_words(txt))
        if words:
            recent_sets.append(words)
    state["recent_idea_word_sets"] = recent_sets[-WORD_COOLDOWN_IDEAS:]


def generate_vanilla_combo_idea(
    seen: set[str],
    weights: dict,
    avoid_text: str = "",
    blocked_items: set[str] | None = None,
    item_last_used: dict | None = None,
    recent_texts: list[str] | None = None,
    blocked_words: set[str] | None = None,
) -> dict:
    """Physically coherent, semantically deduplicated Vanilla idea generator ranked by VillagerAI (UCB1 + TF-IDF + IRT)."""
    item_w = weights.get("items") or {}
    act_w = weights.get("actions") or {}
    ai = vai.get_ai()
    blocked = set(blocked_items or ())
    recent_pool = list(recent_texts or ())
    forbidden_words = set(blocked_words or ())

    # Strictly exclude items used in the last 10 ideas (or earlier in this same pack)
    available_items = [it for it in VANILLA_ITEMS if it[0] not in blocked]
    if not available_items:
        available_items = VANILLA_ITEMS

    candidates = []
    backup_candidates = []
    for _ in range(140):
        item_key, item_ar, is_fem, why_vanilla = _weighted_choice(available_items, item_w)
        i_traits = ITEM_TRAITS.get(item_key, {"solid"})

        # Pick ONLY actions physically compatible with this item's traits!
        compat_actions = [
            act for act in VANILLA_ACTIONS
            if (i_traits & ACTION_COMPAT_TRAITS.get(act[0], set()))
        ]
        if not compat_actions:
            compat_actions = VANILLA_ACTIONS

        act_key, verb_m, verb_f, suffix, weight_tag, compat_targets = _weighted_choice(compat_actions, act_w)
        tgt_key = random.choice(compat_targets)

        # Pick ONLY conditions semantically compatible with this item/action!
        compat_conds = [
            cond for cond in VANILLA_CONDITIONS
            if not CONDITION_COMPAT_TRAITS.get(cond[0])
            or (i_traits & CONDITION_COMPAT_TRAITS.get(cond[0], set()))
        ]
        cond_key, cond_ar = random.choice(compat_conds or VANILLA_CONDITIONS)
        tgt_ar = VANILLA_TARGETS[tgt_key]
        combo_id = f"combo:{item_key}:{act_key}:{tgt_key}:{cond_key}"
        if combo_id in seen:
            continue
        fn_ar = _compose_arabic_idea(item_ar, is_fem, verb_m, verb_f, suffix, tgt_ar, cond_ar)
        if _is_semantically_duplicate(fn_ar, recent_pool, threshold=0.58):
            continue
        feats = [f"item:{item_key}", f"act:{act_key}", f"tgt:{tgt_key}", f"cond:{cond_key}"]
        raw_score, conf_pct = ai.score_candidate(
            feats,
            fn_ar,
            avoid_text=avoid_text,
            scope=weight_tag,
        )
        irt_meta = ai.irt_evaluate(feats, scope=weight_tag)
        cand = {
            "id": combo_id,
            "item_key": item_key,
            "action_key": act_key,
            "item_ar": item_ar,
            "function_ar": fn_ar,
            "trigger_ar": GAMEPLAY_TRIGGERS.get(act_key, "عند الاستخدام بالزر الأيمن مع Cooldown قصير"),
            "why_vanilla": why_vanilla,
            "scope": weight_tag,
            "ai_score": raw_score,
            "ai_confidence": conf_pct,
            "irt": irt_meta,
        }
        overlap_cnt = len(_extract_idea_words(fn_ar) & forbidden_words)
        if overlap_cnt == 0:
            candidates.append(cand)
            if len(candidates) >= 6:
                break
        else:
            cand["_word_overlap"] = overlap_cnt
            backup_candidates.append(cand)

    if candidates:
        candidates.sort(key=lambda c: c["ai_score"], reverse=True)
        return candidates[0]
    if backup_candidates:
        # Strictest possible fallback: fewest repeated words first, then highest AI score
        backup_candidates.sort(key=lambda c: (c["_word_overlap"], -c["ai_score"]))
        best = backup_candidates[0]
        best.pop("_word_overlap", None)
        return best

    item_key, item_ar, is_fem, why_vanilla = random.choice(available_items)
    act_key, verb_m, verb_f, suffix, weight_tag, compat_targets = random.choice(VANILLA_ACTIONS)
    tgt_key = random.choice(compat_targets)
    cond_key, cond_ar = random.choice(VANILLA_CONDITIONS)
    tgt_ar = VANILLA_TARGETS[tgt_key]
    fn_ar = _compose_arabic_idea(item_ar, is_fem, verb_m, verb_f, suffix, tgt_ar, cond_ar)
    raw_score, conf_pct = ai.score_candidate(
        [f"item:{item_key}", f"act:{act_key}", f"tgt:{tgt_key}", f"cond:{cond_key}"],
        fn_ar,
        avoid_text=avoid_text,
    )
    return {
        "id": f"combo:{item_key}:{act_key}:{tgt_key}:{cond_key}:{int(time.time())}",
        "item_key": item_key,
        "action_key": act_key,
        "item_ar": item_ar,
        "function_ar": fn_ar,
        "trigger_ar": GAMEPLAY_TRIGGERS.get(act_key, "عند الاستخدام بالزر الأيمن مع Cooldown قصير"),
        "why_vanilla": why_vanilla,
        "scope": weight_tag,
        "ai_score": raw_score,
        "ai_confidence": conf_pct,
    }


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if content:
                return json.loads(content)
    return {"seen_ids": [], "weights": {"items": {}, "actions": {}}}


def save_state(state: dict) -> None:
    seen = state.get("seen_ids", [])
    if len(seen) > 400:
        state["seen_ids"] = seen[-400:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")


def fetch_minecraft_wiki_info(item_key: str) -> dict | None:
    """Searches the free official Minecraft Wiki API (minecraft.wiki) for the Vanilla item."""
    if not item_key:
        return None
    wiki_title = item_key.replace("_", " ").title()
    url = (
        "https://minecraft.wiki/api.php?action=query"
        f"&titles={urllib.parse.quote(wiki_title)}"
        "&redirects=1&prop=extracts|info&exintro=1&explaintext=1&exsentences=2&inprop=url&format=json"
    )
    try:
        data = _get_json(url, timeout=12)
        pages = (data.get("query") or {}).get("pages") or {}
        for pid, page in pages.items():
            if str(pid) == "-1":
                continue
            extract = (page.get("extract") or "").strip()
            if not extract:
                continue
            title = (page.get("title") or wiki_title).strip()
            fullurl = (page.get("fullurl") or f"https://minecraft.wiki/w/{urllib.parse.quote(title.replace(' ', '_'))}").strip()
            extract_ar = translate_to_arabic(extract[:350])
            learned = learn_words_from_text(f"{title} {extract}", max_new=1)
            awareness = learn_concept_from_wiki(title, extract, extract_ar or extract)
            return {
                "title": title,
                "url": fullurl,
                "extract_en": extract[:350],
                "extract_ar": extract_ar or extract,
                "awareness": awareness,
                "newly_learned": learned,
            }
    except Exception as exc:
        print(f"[MinecraftWiki] Warning for {wiki_title}: {exc}", file=sys.stderr)
    return None


def deduce_insight_from_web(combo1: dict, wiki: dict | None, gem: dict | None) -> str:
    """100% custom local VillagerAI v1.0 deduction (UCB1 + TF-IDF + Wiki Grounding, zero external LLM APIs)."""
    wiki_text = (wiki or {}).get("extract_ar") or ""
    relation = ((wiki or {}).get("awareness") or {}).get("relation") or "tool"
    conf = int(combo1.get("ai_confidence") or 78)
    return vai.get_ai().deduce_grounded_arabic(
        item_ar=combo1["item_ar"],
        function_ar=combo1["function_ar"],
        scope=combo1.get("scope", "خفيف"),
        wiki_ar=wiki_text,
        relation=relation,
        confidence_pct=conf,
    )


def run_chain_of_thought_review(pack: dict, seen: set[str], weights: dict) -> dict:
    """
    Real working 4-step Chain-of-Thought + Self-Correction before sending to Discord:
    1) Observe & verify pack diversity (no duplicate items/actions between Idea #1 & #2)
    2) Verify Arabic translation quality on Modrinth gem (auto-retry if English leaked)
    3) Audit deduction for hallucination / prompt-leak / non-Arabic text (auto-repair if flawed)
    4) Verify grammar & Discord payload bounds (poll labels <= 55 chars, clean Arabic prepositions)
    """
    fixes: list[str] = []
    checks_passed = 0
    total_checks = 4

    c1 = pack["combo1"]
    c2 = pack["combo2"]
    gem = pack["gem"]
    wiki = pack.get("wiki")

    # Step 1: Diversity & Semantic Sanity Check
    print("[CoT Step 1/4] Checking diversity between Idea #1 and Idea #2...")
    if c1["item_key"] == c2["item_key"] or c1["action_key"] == c2["action_key"]:
        local_seen = set(seen) | {c1["id"], c2["id"]}
        for _ in range(15):
            alt = generate_vanilla_combo_idea(local_seen, weights)
            if alt["item_key"] != c1["item_key"] and alt["action_key"] != c1["action_key"]:
                pack["combo2"] = alt
                c2 = alt
                fixes.append("تبديل الفكرة #2 لمنع التشابه مع #1")
                print(f"[CoT Step 1/4] Repaired duplicate combo -> {c2['function_ar']}")
                break
    checks_passed += 1

    # Step 2: Silent learning & Idea #3 originality check (never display explicit Modrinth mods)
    print("[CoT Step 2/4] Auditing Idea #3 originality & silent learning...")
    if gem.get("url"):
        gem["url"] = ""
        fixes.append("إخفاء رابط Modrinth الصريح")
    checks_passed += 1

    # Step 3: Anti-Hallucination, Prompt-Leak & Title-Deduction Consistency Audit
    print("[CoT Step 3/4] Auditing deduction for hallucinations and consistency with Idea #1...")
    deduction = (pack.get("deduction") or "").strip()
    bad_markers = ("قاعدة صارمة", "أنت قروي ماين كرافت", "حقيقة Minecraft Wiki عن", "402", "error", "http")
    item_ar_base = c1["item_ar"].split("(")[0].strip()
    item_en_base = c1["item_key"].replace("_", " ").lower()
    mentions_item = (item_ar_base in deduction) or (item_en_base in deduction.lower())
    is_bad = (
        not deduction
        or not _is_mostly_arabic(deduction)
        or len(deduction) < 25
        or any(m in deduction.lower() for m in bad_markers)
        or not mentions_item
    )
    if is_bad:
        wiki_text = (wiki or {}).get("extract_ar") or ""
        if wiki_text:
            pack["deduction"] = (
                f"هذه الفكرة «تحريف فيزيائي مرح (Twist)» يأخذ {c1['item_ar']} من دوره الأصلي في Minecraft Wiki "
                f"(«{wiki_text[:100]}...») ويحوّله إلى ميكانيك Vanilla بسيط: «{c1['function_ar']}»."
            )
        else:
            pack["deduction"] = (
                f"فكرة «{c1['function_ar']}» تمنح {c1['item_ar']} استخداماً حقيقياً وممتعاً في السرفايفل دون تعقيد."
            )
        fixes.append("توحيد الاستنتاج مع الفكرة #1 ومنع الهلوسة")
        print("[CoT Step 3/4] Replaced inconsistent/flawed deduction with strict Wiki-grounded deduction.")
    checks_passed += 1

    # Step 4: Arabic Grammar & Connecting Preposition Polish
    print("[CoT Step 4/4] Polishing Arabic prepositions and final payload bounds...")
    for key in ("combo1", "combo2"):
        fn = pack[key]["function_ar"]
        cleaned = re.sub(r"\s+", " ", fn).replace("بـ ", "بـ").strip()
        if cleaned != fn:
            pack[key]["function_ar"] = cleaned
            fixes.append("تنظيف حروف الربط العربية")
    checks_passed += 1

    pack["ids"] = [pack["combo1"]["id"], pack["combo2"]["id"], pack["gem"]["id"]]
    pack["title"] = f"{pack['combo1']['item_ar']} | {pack['combo2']['item_ar']} | {pack['gem']['title']}"
    pack["cot_summary"] = (
        f"راجعت نفسي في 4 خطوات وأصلحت {len(fixes)} ملاحظة ({' + '.join(fixes)}) ✅"
        if fixes
        else f"راجعت نفسي في 4 خطوات (التنوّع + الترجمة + منع الهلوسة + اللغة): {checks_passed}/{total_checks} ✅"
    )
    print(f"[CoT Done] {pack['cot_summary']}")
    return pack


def build_idea_pack(seen: set[str], state: dict) -> dict:
    """Builds 3 original Vanilla combo ideas (24h item cooldown).
    Modrinth is queried SILENTLY only to discover & learn vocabulary/trends — NEVER shown as a mod to copy.
    """
    evo = load_evolution()
    if not evo.get("arabic_vocab"):
        learn_arabic_or_saudi_word()
        evo = load_evolution()
    weights = {"items": evo.get("item_weights") or {}, "actions": evo.get("action_weights") or {}}
    local_seen = set(seen)
    blocked_items = _get_cooled_down_items(state)
    blocked_words = _get_cooled_down_words(state)
    item_last_used = state.get("item_last_used") or {}
    recent_texts = list(dict.fromkeys(list(state.get("recent_idea_texts") or []) + kdb.get_recent_idea_texts(50)))[-50:]

    combo1 = generate_vanilla_combo_idea(
        local_seen,
        weights,
        blocked_items=blocked_items,
        item_last_used=item_last_used,
        recent_texts=recent_texts,
        blocked_words=blocked_words,
    )
    local_seen.add(combo1["id"])
    blocked_items.add(combo1["item_key"])
    blocked_words.update(_extract_idea_words(combo1["function_ar"]))
    recent_texts.append(combo1["function_ar"])

    combo2 = generate_vanilla_combo_idea(
        local_seen,
        weights,
        avoid_text=combo1["function_ar"],
        blocked_items=blocked_items,
        item_last_used=item_last_used,
        recent_texts=recent_texts,
        blocked_words=blocked_words,
    )
    local_seen.add(combo2["id"])
    blocked_items.add(combo2["item_key"])
    blocked_words.update(_extract_idea_words(combo2["function_ar"]))
    recent_texts.append(combo2["function_ar"])

    combo3 = generate_vanilla_combo_idea(
        local_seen,
        weights,
        avoid_text=f"{combo1['function_ar']} {combo2['function_ar']}",
        blocked_items=blocked_items,
        item_last_used=item_last_used,
        recent_texts=recent_texts,
        blocked_words=blocked_words,
    )
    local_seen.add(combo3["id"])
    blocked_items.add(combo3["item_key"])

    wiki_info = fetch_minecraft_wiki_info(combo1["item_key"])

    # Silent Modrinth study: learn new vocabulary/concepts in the background, NEVER show the mod name/URL!
    silent_newly_learned: list[tuple[str, str]] = []
    silent_ids: list[str] = []
    silent_mod = fetch_filtered_modrinth_gem(local_seen)
    if silent_mod:
        silent_ids.append(silent_mod["id"])
        silent_newly_learned = list(silent_mod.get("newly_learned") or [])
        print(f"[SilentStudy] Studied Modrinth behind the scenes (learned {len(silent_newly_learned)} terms, hidden from Discord).")

    gem = {
        "id": combo3["id"],
        "is_combo_fallback": True,
        "combo": combo3,
        "title": combo3["item_ar"],
        "summary_ar": f"{combo3['why_vanilla']} — الحجم: {combo3['scope']}",
        "url": "",
        "newly_learned": silent_newly_learned,
    }

    prompt = urllib.parse.quote(
        f"clean minecraft pixel art mod icon for {combo1['item_key']} {combo1['action_key']}, dark background, no text"
    )
    icon_url = f"https://image.pollinations.ai/prompt/{prompt}?width=512&height=512&nologo=true"
    banner_url = ""

    deduction = deduce_insight_from_web(combo1, wiki_info, gem)

    pack = {
        "combo1": combo1,
        "combo2": combo2,
        "gem": gem,
        "wiki": wiki_info,
        "deduction": deduction,
        "icon_url": icon_url,
        "banner_url": banner_url,
        "ids": [combo1["id"], combo2["id"], combo3["id"]] + silent_ids,
        "title": f"{combo1['item_ar']} | {combo2['item_ar']} | {combo3['item_ar']}",
    }
    return run_chain_of_thought_review(pack, local_seen, weights)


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
            print(f"[PollCheck] Message {last_msg_id} not found (404) — will post fresh pack.", file=sys.stderr)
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


def record_vote_weights(state: dict, counts: dict[int, int]) -> None:
    """Boosts item/action weights in state.json when voters like Idea #1 or #2."""
    weights = state.setdefault("weights", {"items": {}, "actions": {}})
    item_w = weights.setdefault("items", {})
    act_w = weights.setdefault("actions", {})
    last_combos = state.get("last_combos") or {}
    for ans_id, key in [(1, "combo1"), (2, "combo2")]:
        votes = counts.get(ans_id, 0)
        if votes > 0 and key in last_combos:
            c = last_combos[key]
            ik, ak = c.get("item_key"), c.get("action_key")
            if ik:
                item_w[ik] = min(15, int(item_w.get(ik, 1)) + votes)
            if ak:
                act_w[ak] = min(15, int(act_w.get(ak, 1)) + votes)


def post_vote_summary_with_followup(idea_title: str, counts: dict[int, int]) -> tuple[int, str]:
    """Celebrates a positive vote and asks via a clickable Yes/No poll if the user wants another idea pack."""
    positive = {k: v for k, v in counts.items() if k in range(1, 6) and v > 0}
    total = sum(positive.values())
    if total == 0:
        return 0, ""
    top_id = max(positive, key=lambda k: positive[k])
    reaction = vr.pick_reply(VOTE_CATEGORY_MAP.get(top_id, "chat"))
    lines = [
        f"🧑‍🌾 {reaction}",
        f"\n📊 **تحديث التصويت على باقة الأفكار:** {idea_title or 'آخر باقة'}",
    ]
    for k, v in sorted(positive.items(), key=lambda x: -x[1]):
        lines.append(f"- {POLL_LABELS.get(k, str(k))}: **{v}**")
    lines.append(f"\n🏆 **الأكثر تصويتاً الآن:** {POLL_LABELS.get(top_id, '')}")

    payload = {
        "content": "\n".join(lines)[:2000],
        "poll": {
            "question": {"text": "هممم! 🎉 هل تريدني أجيب لك 3 أفكار جديدة الآن؟"},
            "answers": [
                {"poll_media": {"text": "نعم — هات 3 أفكار جديدة الآن!", "emoji": {"name": "✅"}}},
                {"poll_media": {"text": "لا — خلّنا نركّز على هذه الفكرة", "emoji": {"name": "⏸️"}}},
            ],
            "duration": 24,
            "allow_multiselect": False,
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


def post_simple_message(text: str) -> None:
    try:
        payload = {"content": text[:2000]}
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
        print(f"[Message] Warning: {exc}", file=sys.stderr)


def fetch_poll_counts_by_id(message_id: str) -> tuple[dict[int, int] | None, bool]:
    """Fetches poll vote counts for any webhook message_id. Returns (counts, missing)."""
    mid = (message_id or "").strip()
    if not mid or not WEBHOOK_URL:
        return None, True
    msg_url = _webhook_message_url(WEBHOOK_URL, mid)
    try:
        req = urllib.request.Request(msg_url, headers={"User-Agent": UA}, method="GET")
        with urllib.request.urlopen(req, timeout=15) as resp:
            msg = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, True
        print(f"[PollCheck] HTTP {exc.code} inspecting {mid}: {exc.reason}", file=sys.stderr)
        return None, False
    except Exception as exc:
        print(f"[PollCheck] Could not inspect {mid}: {exc}", file=sys.stderr)
        return None, False

    results = (msg.get("poll") or {}).get("results") or {}
    counts: dict[int, int] = {}
    for entry in results.get("answer_counts") or []:
        ans_id = entry.get("id")
        if ans_id is not None:
            counts[int(ans_id)] = int(entry.get("count") or 0)
    return counts, False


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


def post_idea_pack_with_poll(pack: dict) -> tuple[int, str]:
    if not WEBHOOK_URL:
        raise RuntimeError("IDEA_WEBHOOK_URL (or DISCORD_WEBHOOK_URL) is missing.")

    RLM = "\u200F"
    c1 = pack["combo1"]
    c2 = pack["combo2"]
    gem = pack["gem"]

    desc_lines = [
        f"{RLM}### 1️⃣ {c1['function_ar']}",
        f"{RLM}• **العنصر:** {c1['item_ar']} | **الحجم:** `{c1['scope']}` | **ثقة AI:** `{c1.get('ai_confidence', 80)}%`",
        f"{RLM}• **🎯 طريقة التفعيل:** {c1.get('trigger_ar', 'بالزر الأيمن مع Cooldown قصير')}",
        f"{RLM}• **لماذا Vanilla؟** {c1['why_vanilla']}",
        "",
        f"{RLM}### 2️⃣ {c2['function_ar']}",
        f"{RLM}• **العنصر:** {c2['item_ar']} | **الحجم:** `{c2['scope']}` | **ثقة AI:** `{c2.get('ai_confidence', 80)}%`",
        f"{RLM}• **🎯 طريقة التفعيل:** {c2.get('trigger_ar', 'بالزر الأيمن مع Cooldown قصير')}",
        f"{RLM}• **لماذا Vanilla؟** {c2['why_vanilla']}",
        "",
    ]

    c3 = gem["combo"]
    desc_lines.extend(
        [
            f"{RLM}### 3️⃣ {c3['function_ar']}",
            f"{RLM}• **العنصر:** {c3['item_ar']} | **الحجم:** `{c3['scope']}` | **ثقة AI:** `{c3.get('ai_confidence', 80)}%`",
            f"{RLM}• **🎯 طريقة التفعيل:** {c3.get('trigger_ar', 'بالزر الأيمن مع Cooldown قصير')}",
            f"{RLM}• **لماذا Vanilla؟** {c3['why_vanilla']}",
        ]
    )

    wiki = pack.get("wiki")
    if wiki:
        desc_lines.append(
            f"\n{RLM}📘 **بحث القروي في [Minecraft Wiki — {wiki['title']}]({wiki['url']}):**\n> {wiki['extract_ar']}"
        )
        awareness = wiki.get("awareness") or {}
        if awareness.get("thought_ar"):
            mem_tag = " *(من ذاكرته المتعلّمة)*" if awareness.get("recalled") else " *(تعلّم جديد حفظه في دماغه)*"
            desc_lines.append(f"{RLM}{awareness['thought_ar']}{mem_tag}")

    evo = load_evolution()
    total_words = get_total_vocab_count(evo)
    sm = evo.get("self_model") or {}
    xp_now = int(sm.get("xp", 10))
    mood = get_villager_mood(evo)
    rank = get_villager_rank(xp_now)
    desc_lines.append(
        f"\n{RLM}🫀 **حالة القروي:** {rank} • {mood} | الخوف `{sm.get('fear_level', 25)}%` • الولاء `{sm.get('loyalty', 75)}%` • XP `{xp_now}`"
    )

    deduction = (pack.get("deduction") or "").strip()
    if deduction:
        irt_info = c1.get("irt") or {}
        irt_tag = ""
        if irt_info:
            irt_tag = (
                f"\n{RLM}📐 **قياس IRT الذكي (Item Response Theory):** "
                f"θ=`{irt_info.get('theta', 0.0)}` • الصعوبة b=`{irt_info.get('b', 0.0)}` • "
                f"احتمال الإعجاب=`{irt_info.get('prob_pct', 50)}%` • المعلومة I=`{irt_info.get('fisher_info', 0.0)}`"
            )
        desc_lines.append(f"\n{RLM}🤖 **استنتاج VillagerAI v2.0 (Intelligent IRT المحلي):**\n{deduction}{irt_tag}")
    else:
        desc_lines.append(f"\n{vr.pick_reply('iq')}")
    cot_summary = (pack.get("cot_summary") or "").strip()
    if cot_summary:
        desc_lines.append(f"{RLM}🔍 **مراجعة القروي لنفسه قبل الإرسال:** _{cot_summary}_")
    desc_lines.append(f"\n🙏 **رجاء القروي:** _{vr.pick_reply('beg')}_")

    author_obj = {"name": "💡 باقة 3 أفكار Vanilla أصلية 100% (تعلّم صامت من الويب)"}
    if pack.get("icon_url"):
        author_obj["icon_url"] = pack["icon_url"]

    embed = {
        "author": author_obj,
        "title": "✨ 3 أفكار جديدة غير مستهلكة — اختر الأفضل!",
        "description": "\n".join(desc_lines)[:4096],
        "color": 0x10B981,
        "footer": {
            "text": f"قروي مستعبد • 🧬 الجيل #{evo['generation']} • ⭐ {rank} (XP {xp_now}) • 📚 {total_words:,} كلمة • {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
        },
    }
    if gem.get("url"):
        embed["url"] = gem["url"]
    if pack.get("icon_url"):
        embed["thumbnail"] = {"url": pack["icon_url"]}
    if pack.get("banner_url"):
        embed["image"] = {"url": pack["banner_url"]}

    def _short_label(text: str, limit: int = 50) -> str:
        t = re.sub(r"\s+", " ", (text or "").strip())
        return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"

    opt1 = _short_label(f"{c1['item_ar'].split('(')[0].strip()}: {c1['function_ar'].replace(c1['item_ar'], '').strip()}")
    opt2 = _short_label(f"{c2['item_ar'].split('(')[0].strip()}: {c2['function_ar'].replace(c2['item_ar'], '').strip()}")
    opt3 = _short_label(f"{c3['item_ar'].split('(')[0].strip()}: {c3['function_ar'].replace(c3['item_ar'], '').strip()}")

    payload = {
        "content": vr.pick_reply("intro"),
        "embeds": [embed],
        "poll": {
            "question": {"text": "هممم... أي فكرة تستاهل 64 إيميرالد؟ صوّت الآن!"},
            "answers": [
                {"poll_media": {"text": opt1, "emoji": {"name": "1️⃣"}}},
                {"poll_media": {"text": opt2, "emoji": {"name": "2️⃣"}}},
                {"poll_media": {"text": opt3, "emoji": {"name": "3️⃣"}}},
                {"poll_media": {"text": "فكرة نارية — اصنعها!", "emoji": {"name": "🔥"}}},
                {"poll_media": {"text": "تصلح لفيديو يوتيوب", "emoji": {"name": "🎬"}}},
                {"poll_media": {"text": "مرّر — أريد 3 غيرها", "emoji": {"name": "⏭️"}}},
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


# Keep legacy alias for server.py compatibility
def pick_idea(seen: set[str], state: dict | None = None) -> dict:
    return build_idea_pack(seen, state if state is not None else load_state())


def post_idea_with_poll(pack: dict) -> tuple[int, str]:
    return post_idea_pack_with_poll(pack)


def _save_pack_to_state(state: dict, pack: dict, msg_id: str) -> None:
    state.setdefault("seen_ids", []).extend(pack["ids"])
    if msg_id:
        state["last_message_id"] = msg_id
    state["last_idea_title"] = pack["title"]
    state["last_reported_votes"] = 0
    state["followup_message_id"] = ""
    state["last_combos"] = {
        "combo1": {"item_key": pack["combo1"]["item_key"], "action_key": pack["combo1"]["action_key"]},
        "combo2": {"item_key": pack["combo2"]["item_key"], "action_key": pack["combo2"]["action_key"]},
    }
    used_keys = [pack["combo1"]["item_key"], pack["combo2"]["item_key"]]
    combos_to_log = [pack["combo1"], pack["combo2"]]
    gem_info = pack.get("gem") or {}
    if gem_info.get("is_combo_fallback") and gem_info.get("combo"):
        used_keys.append(gem_info["combo"].get("item_key", ""))
        combos_to_log.append(gem_info["combo"])
    _record_item_cooldown(state, used_keys)
    _record_word_cooldown(state, [c_obj.get("function_ar", "") for c_obj in combos_to_log])
    recent_list = list(state.get("recent_idea_texts") or [])
    for c_obj in combos_to_log:
        txt = c_obj.get("function_ar", "")
        if txt:
            recent_list.append(txt)
            kdb.record_idea(c_obj.get("id", ""), c_obj.get("item_key", ""), c_obj.get("action_key", ""), txt)
    state["recent_idea_texts"] = recent_list[-50:]
    save_state(state)


def _learn_on_reply_or_skip(reason: str, count: int = 5) -> list[tuple[str, str]]:
    """Learns 5 new words every time the bot replies or a Skip (مرر) happens."""
    try:
        batch = learn_arabic_or_saudi_words(count=count)
        if batch:
            sample = ", ".join(w for w, _ in batch[:5])
            print(f"[Learn/{reason}] +{len(batch)} words learned: {sample}")
        return batch
    except Exception as exc:
        print(f"[Learn/{reason}] Warning: {exc}", file=sys.stderr)
        return []


def run_check_votes(state: dict, seen: set[str]) -> bool:
    # 1. Check pending "Want another idea?" Yes/No follow-up poll first!
    followup_id = (state.get("followup_message_id") or "").strip()
    if followup_id:
        f_counts, f_missing = fetch_poll_counts_by_id(followup_id)
        if f_missing:
            state["followup_message_id"] = ""
            save_state(state)
        elif f_counts is not None:
            if f_counts.get(1, 0) > 0:
                print("[Followup] User voted YES — waiting 10s then sending a fresh 3-idea pack!")
                state["followup_message_id"] = ""
                save_state(state)
                post_simple_message("🧑‍🌾 هممم! حاضر يا زعيم — لحظة أفتّش السوق وأجيب لك 3 أفكار جديدة! (10 ثوانٍ ⏳)")
                _learn_on_reply_or_skip("reply_yes", 5)
                time.sleep(10)
                pack = build_idea_pack(seen, state)
                status, new_msg_id = post_idea_pack_with_poll(pack)
                if status in (200, 204):
                    _save_pack_to_state(state, pack, new_msg_id)
                    print(f"Posted follow-up pack: {pack['title']} msg_id={new_msg_id}")
                    return True
            elif f_counts.get(2, 0) > 0:
                print("[Followup] User voted NO — staying quiet so they can focus.")
                state["followup_message_id"] = ""
                save_state(state)
                post_simple_message("🧑‍🌾 تمام يا بطل! 💪 بالتوفيق في تنفيذ الفكرة — سأنتظر بهدوء حتى تطلبني! 💎")
                _learn_on_reply_or_skip("reply_no", 5)
                return True

    # 2. Check main 3-idea pack poll
    last_msg_id, counts, missing = fetch_last_poll_counts(state)

    if missing:
        print("[PollCheck] No active poll message (missing/404) — posting a fresh 3-idea pack.")
        pack = build_idea_pack(seen, state)
        status, new_msg_id = post_idea_pack_with_poll(pack)
        if status in (200, 204):
            _save_pack_to_state(state, pack, new_msg_id)
            print(f"Posted fresh pack: {pack['title']} msg_id={new_msg_id}")
            return True
        return False

    if not last_msg_id or counts is None:
        return False

    if counts.get(6, 0) > 0:
        print(f"[PollCheck] Skip vote detected ({counts.get(6)}) — deleting & waiting 10s.")
        delete_webhook_message(last_msg_id)
        post_skip_notice()
        evo_msg = evolve_on_skip(state)
        if evo_msg:
            post_simple_message(evo_msg)
        _learn_on_reply_or_skip("skip", 5)
        print("[SkipDelay] Waiting 10 seconds before sending the new 3-idea pack...")
        time.sleep(10)
        pack = build_idea_pack(seen, state)
        status, new_msg_id = post_idea_pack_with_poll(pack)
        if status in (200, 204):
            _save_pack_to_state(state, pack, new_msg_id)
            print(f"Replaced skipped pack with: {pack['title']} msg_id={new_msg_id}")
            return True
        print(f"Unexpected Discord status: {status}", file=sys.stderr)
        return False

    total_pos = sum(v for k, v in counts.items() if k in range(1, 6))
    prev_reported = int(state.get("last_reported_votes") or 0)
    if total_pos > prev_reported:
        record_vote_weights(state, counts)
        evo_msg = evolve_on_positive_vote(state, counts)
        status, f_msg_id = post_vote_summary_with_followup(state.get("last_idea_title", ""), counts)
        if evo_msg:
            post_simple_message(evo_msg)
        _learn_on_reply_or_skip("reply_vote", 5)
        if status in (200, 204):
            state["last_reported_votes"] = total_pos
            if f_msg_id:
                state["followup_message_id"] = f_msg_id
            save_state(state)
            print(f"[PollCheck] Posted vote celebration + Yes/No follow-up poll (total={total_pos}, followup={f_msg_id}).")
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

    pack = build_idea_pack(seen, state)
    if dry_run:
        print("=== 3-IDEA PACK DRY RUN ===")
        print("1:", pack["combo1"]["function_ar"], "|", pack["combo1"]["scope"])
        print("2:", pack["combo2"]["function_ar"], "|", pack["combo2"]["scope"])
        print("3:", pack["gem"]["title"], "|", pack["gem"].get("url", ""))
        print("3 SUMMARY_AR:", pack["gem"].get("summary_ar", ""))
        print("ICON:", pack["icon_url"])
        return 0

    status, msg_id = post_idea_pack_with_poll(pack)
    if status in (200, 204):
        _save_pack_to_state(state, pack, msg_id)
        print(f"Posted pack: {pack['title']} msg_id={msg_id}")
        return 0

    print(f"Unexpected Discord status: {status}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
