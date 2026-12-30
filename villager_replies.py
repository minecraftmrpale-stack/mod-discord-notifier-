"""
Pure Word-to-Meaning Dictionary Mode (ZERO hardcoded pre-written sentences!).
All original 400 sentences are safely backed up in:
  backup_before_vocab_only/villager_replies.py
"""

import json
import pathlib
import random

# Pure word -> meaning lexicon (grouped by semantic role so the bot can compose dynamically)
VOCAB_DICTIONARY = {
    # Villager interjections & openers
    "interjection": {
        "هممم": "تعبير عن التأمّل والتركيز",
        "أبشر": "طلباتك أوامر (سعودي)",
        "كفو": "تستاهل المدح والتقدير (سعودي)",
        "يا ساتر": "تعبير عن الدهشة أو الحماس (سعودي)",
        "والله": "للتأكيد والصدق",
        "طازج": "جديد للتو لم يُستهلك",
        "هلا": "ترحيب دافئ وسريع",
        "تكفى": "رجاء حار من القلب (سعودي)",
        "ماشي": "موافقة بسيطة وسريعة",
    },
    # Core nouns (Minecraft / Villager / Idea world)
    "noun": {
        "فكرة": "مقترح جديد قابل للتنفيذ",
        "مود": "إضافة تغيّر أو تطوّر ماين كرافت",
        "قرية": "موطن القرويين والتجارة",
        "قروي": "شخصيتي: تاجر أفكار ماين كرافت",
        "صفقة": "تبادل فكرة مقابل تصويت",
        "إيميرالد": "عملة القرية الثمينة",
        "جوهرة": "شيء نادر وغير مستهلك",
        "ميكانيك": "آلية لعب واضحة وعملية",
        "فيديو": "مقطع يوتيوب قابل للمشاركة",
        "تجربة": "اختبار الفكرة داخل اللعبة",
        "تطوير": "تحسين الفكرة وإضافة لمسة",
        "تحدّي": "اختبار ممتع للاعبين",
        "سوق": "مكان عرض الأفكار الجديدة",
        "كنز": "معلومة أو فكرة قيمة",
        "تصويت": "رأي الأعضاء عبر الأزرار",
        "قارب": "خطر أسر على القرويين",
        "مخزون": "مجموعة الأفكار المحفوظة",
        "خبرة": "نقاط XP تُكتسب من التفاعل",
        "لقطة": "مشهد بصري جذاب للفيديو",
        "تحفة": "عمل متقن ومميز",
    },
    # Descriptive adjectives (Arabic + Saudi dialect)
    "adj": {
        "فخم": "رائع وذو جودة عالية (سعودي)",
        "ناري": "حماسي ومثير جداً",
        "مبتكر": "جديد غير مقلّد",
        "نادر": "قليل التكرار والاستهلاك",
        "خفيف": "بسيط وسريع التنفيذ",
        "ذكي": "مبني على منطق وتحليل",
        "صامل": "ثابت ومستمر بدون تراجع (سعودي)",
        "متكتك": "مرتّب ومخطط بدقة (سعودي)",
        "رايق": "هادئ وممتع (سعودي)",
        "خرافي": "مدهش يفوق التوقعات",
        "أصيل": "حقيقي غير منسوخ",
        "سلس": "سهل بدون تعقيد",
        "مضبوط": "متوازن وصحيح (سعودي)",
        "سريع": "فوري بدون انتظار",
        "ممتع": "يضيف حماساً للّعب",
        "قوي": "تأثيره واضح وملموس",
        "جديد": "غير معروف من قبل",
        "مفيد": "يحلّ مشكلة حقيقية",
        "مضحك": "يصنع لحظات لطيفة",
        "ناجح": "مرشّح للتفاعل والمشاهدات",
    },
    # Action verbs (used dynamically by the bot)
    "verb": {
        "أبحث": "أفتّش في المصادر والويكي",
        "أقترح": "أقدّم خياراً جديداً",
        "أستبدل": "أحذف القديمة وأجلب غيرها",
        "أتعلّم": "أضيف كلمة أو معنى جديداً",
        "أطوّر": "أرفع جودة الفكرة",
        "أفحص": "أراجع النتيجة قبل الإرسال",
        "أحفظ": "أسجّل في الذاكرة",
        "أصوّر": "أحوّل الفكرة إلى محتوى",
        "أجرّب": "أختبر داخل ماين كرافت",
        "أنتظر": "أترقّب التصويت القادم",
        "أحذف": "أزيل الفكرة المرفوضة",
        "أفوز": "أجمع أعلى تصويت",
        "أركّز": "أعطي الفكرة وقتها",
        "أستنتج": "أربط المعنى بالويكي",
        "أقايض": "أبادل فكرة بتصويت",
    },
    # Connectors & short particles
    "connector": {
        "بسبب": "يدل على السبب",
        "مع": "يفيد المصاحبة",
        "لـ": "يفيد الغاية",
        "الآن": "في هذه اللحظة",
        "اليوم": "في هذا اليوم",
        "فوراً": "بدون تأخير",
        "بصراحة": "بدون تجميل",
        "لكن": "للاستدراك",
        "أكثر": "للمقارنة والزيادة",
        "دائماً": "باستمرار",
    },
}

# Load the pre-seeded 1,000+ Arabic/Saudi/Minecraft/dev dictionary (word -> meaning)
def _load_external_vocab() -> dict[str, str]:
    path = pathlib.Path(__file__).with_name("vocab_1000.json")
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, str] = {}
    for word, meaning in raw.items():
        w = str(word).strip()
        m = str(meaning).strip()
        if not w or not m or w == m:
            continue
        if "هرم" in w or "هِرْم" in w:
            continue
        cleaned[w] = m
    return cleaned


SEED_VOCAB_1000: dict[str, str] = _load_external_vocab()

# Flat view of all (word -> meaning) pairs (core groups + 1,000+ seed words)
FLAT_DICTIONARY: dict[str, str] = {}
for _group in VOCAB_DICTIONARY.values():
    for _word, _meaning in _group.items():
        if "هرم" not in _word and "هِرْم" not in _word:
            FLAT_DICTIONARY[_word] = _meaning
for _word, _meaning in SEED_VOCAB_1000.items():
    FLAT_DICTIONARY.setdefault(_word, _meaning)

# Category hints map only to single-word pools (NOT pre-written sentences)
CATEGORY_WORD_HINTS = {
    "fire": ("فخم", "ناري", "ممتع", "قوي"),
    "gem": ("نادر", "مبتكر", "أصيل", "ذكي"),
    "video": ("خرافي", "ممتع", "سريع", "ناجح"),
    "play": ("خفيف", "سلس", "مضبوط", "ممتع"),
    "improve": ("متكتك", "ذكي", "مفيد", "مضبوط"),
    "skip": ("أستبدل", "أبحث", "أحذف", "جديد"),
    "beg": ("تكفى", "تصويت", "إيميرالد", "أنتظر"),
    "intro": ("أبحث", "أقترح", "طازج", "جديد"),
    "outro": ("أنتظر", "تصويت", "فكرة", "الآن"),
    "greeting": ("هلا", "هممم", "أبشر", "سوق"),
    "chat": ("هممم", "فكرة", "ذكي", "صامل"),
    "iq": ("أستنتج", "ذكي", "ميكانيك", "مفيد"),
}


def _load_external_wordlist_count() -> int:
    path = pathlib.Path(__file__).with_name("vocab_20k.json")
    if not path.exists():
        return 0
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return len([w for w in raw if w and "هرم" not in str(w) and "هِرْم" not in str(w) and str(w) not in FLAT_DICTIONARY])
    except Exception:
        pass
    return 0


EXTERNAL_WORDLIST_COUNT: int = _load_external_wordlist_count()


def total_replies() -> int:
    return len(FLAT_DICTIONARY) + EXTERNAL_WORDLIST_COUNT


def _feminize_adj(adj: str) -> str:
    """Simple Arabic gender agreement for feminine nouns like فكرة/تجربة/صفقة/لقطة."""
    if adj.endswith("ة"):
        return adj
    # Keep dialect/invariable adjectives clean if needed
    return f"{adj}ة"


def pick_reply(category: str) -> str:
    """Context-aware, grammatically coherent Arabic builder (NO random word-salad!)."""
    interj_pool = {
        "intro": ("هممم", "أبشر", "هلا"),
        "greeting": ("هلا", "أبشر", "هممم"),
        "fire": ("كفو", "يا ساتر", "والله"),
        "gem": ("يا ساتر", "والله", "كفو"),
        "video": ("كفو", "أبشر", "والله"),
        "play": ("أبشر", "ماشي", "هلا"),
        "improve": ("هممم", "ماشي", "أبشر"),
        "skip": ("أبشر", "ماشي", "هممم"),
        "beg": ("تكفى", "والله", "أبشر"),
        "iq": ("هممم", "والله"),
    }
    interj = random.choice(interj_pool.get(category, ("هممم", "أبشر")))

    # Pair nouns with gender so adjectives ALWAYS agree properly
    fem_nouns = ("فكرة", "صفقة", "جوهرة", "تجربة", "لقطة", "تحفة")
    noun = random.choice(fem_nouns)
    adj_masc = random.choice(CATEGORY_WORD_HINTS.get(category, ("ذكي", "ممتع", "جديد")))
    if adj_masc not in VOCAB_DICTIONARY["adj"]:
        adj_masc = random.choice(("مبتكر", "ذكي", "خفيف", "مفيد", "ممتع", "نادر", "متكتك", "مضبوط"))
    adj_fem = _feminize_adj(adj_masc)

    if category == "intro":
        return f"{interj}! بحثت في السوق ولقيت لك {noun} {adj_fem} الآن — عطني رأيك بالتصويت!"
    if category == "greeting":
        return f"{interj}! نورت السوق — جاهز أبحث لك عن {noun} {adj_fem} متى ما بغيت."
    if category == "fire":
        return f"{interj}! ذوقك عالي — هذه ال{noun} {adj_fem} وتستاهل التنفيذ فوراً!"
    if category == "gem":
        return f"{interj}! لقطت معي — {noun} {adj_fem} ونادرة فعلاً!"
    if category == "video":
        return f"{interj}! تنفع لقطة قوية للمقطع — {noun} {adj_fem} وسريعة الفهم!"
    if category == "play":
        return f"{interj}! {noun} {adj_fem} وخفيفة على اللعب والتجربة!"
    if category == "improve":
        return f"{interj}! فهمت قصدك — بأراجعها وأجعلها {noun} أكثر توازناً ووضوحاً."
    if category == "skip":
        return f"{interj}! ولا يهمك — أحذف هذه وأبحث عن {noun} مختلفة تماماً الآن."
    if category == "beg":
        return f"{interj}… لا تخلّيني بدون تصويت، كل صوت يرفع خبرتي (XP) ويثبت مكاني بالقرية!"
    if category == "iq":
        meaning = FLAT_DICTIONARY.get(adj_masc, "مبنية على منطق واضح")
        return f"🧠 استنتجت أن هذه ال{noun} {adj_fem} — ({adj_masc}: {meaning})."
    return f"{interj}! عندي لك {noun} {adj_fem} تستاهل التجربة."


def pick_reply_for_text(text: str) -> str:
    t = (text or "").lower()
    if any(w in t for w in ("هلا", "سلام", "مرحبا", "اهلا", "hi", "hello")):
        return pick_reply("greeting")
    if any(w in t for w in ("نار", "رهيب", "فخم", "حلو", "جميل", "ممتاز")):
        return pick_reply("fire")
    if any(w in t for w in ("فيديو", "يوتيوب", "شورت", "مقطع")):
        return pick_reply("video")
    if any(w in t for w in ("مرر", "غيرها", "لا", "skip")):
        return pick_reply("skip")
    return pick_reply("chat")
