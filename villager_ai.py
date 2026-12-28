"""
VillagerAI v1.0 — Custom 100% local, zero-dependency Mini-AI Engine (pure Python).
  1. Online Reinforcement Learning (UCB1 Contextual Bandit) on (item, action, target) features.
  2. TF-IDF + Cosine Similarity Vector Memory over liked vs. skipped episodes.
  3. Grounded Arabic Deduction & Reflection Composer (zero hallucinations, zero 402 errors).
"""

import json
import math
import os
import re
from collections import Counter

BRAIN_FILE = "villager_ai_brain.json"

STOPWORDS_AR_EN = {
    "في", "من", "على", "إلى", "عن", "مع", "هذا", "هذه", "التي", "الذي", "أن", "أو", "و",
    "the", "and", "for", "with", "that", "this", "from", "are", "can", "used", "into",
}


AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")


def normalize_arabic(text: str) -> str:
    t = AR_DIACRITICS_RE.sub("", text or "")
    return (
        t.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
    )


def tokenize(text: str) -> list[str]:
    norm = normalize_arabic(text).lower()
    raw = re.findall(r"[\u0600-\u06FFa-zA-Z]{2,}", norm)
    return [t for t in raw if t not in STOPWORDS_AR_EN]


class VillagerAI:
    def __init__(self, path: str = BRAIN_FILE):
        self.path = path
        self.brain = self._load()

    def _default_brain(self) -> dict:
        return {
            "version": "VillagerAI-1.0",
            "total_steps": 1,
            "feature_stats": {},
            "liked_docs": [],
            "skipped_docs": [],
            "doc_freq": {},
            "total_docs": 1,
            "markov_ar": {},
        }

    def _load(self) -> dict:
        base = self._default_brain()
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.loads(f.read().strip() or "{}")
                if isinstance(data, dict):
                    base.update(data)
            except Exception:
                pass
        return base

    def save(self) -> None:
        self.brain["liked_docs"] = list(self.brain.get("liked_docs") or [])[-80:]
        self.brain["skipped_docs"] = list(self.brain.get("skipped_docs") or [])[-80:]
        df = self.brain.get("doc_freq") or {}
        if len(df) > 4000:
            top = sorted(df.items(), key=lambda x: -x[1])[:4000]
            self.brain["doc_freq"] = dict(top)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.brain, f, indent=2, ensure_ascii=False)
            f.write("\n")

    def ucb_score(self, features: list[str], semantic_prior: float = 0.0) -> float:
        total = max(1, int(self.brain.get("total_steps") or 1))
        stats = self.brain.get("feature_stats") or {}
        scores = []
        for feat in features:
            st = stats.get(feat)
            if not st or st.get("pulls", 0) == 0:
                scores.append(1.15 + 0.45 * semantic_prior)
            else:
                pulls = int(st["pulls"])
                avg_r = float(st["reward"]) / pulls
                explore = 0.7 * math.sqrt(math.log(total + 1) / pulls)
                scores.append(avg_r + explore)
        return sum(scores) / max(1, len(scores))

    def reinforce(self, features: list[str], reward: float, text: str = "") -> None:
        self.brain["total_steps"] = int(self.brain.get("total_steps") or 1) + 1
        stats = self.brain.setdefault("feature_stats", {})
        for feat in features:
            st = stats.setdefault(feat, {"pulls": 0, "reward": 0.0})
            st["pulls"] = int(st["pulls"]) + 1
            st["reward"] = round(float(st["reward"]) + float(reward), 4)

        tokens = tokenize(text)
        if tokens:
            self._ingest_tokens(tokens, liked=(reward > 0))
            self.learn_markov(text)

        self.save()

    def _ingest_tokens(self, tokens: list[str], liked: bool) -> None:
        unique_t = set(tokens)
        df = self.brain.setdefault("doc_freq", {})
        for tok in unique_t:
            df[tok] = int(df.get(tok, 0)) + 1
        self.brain["total_docs"] = int(self.brain.get("total_docs") or 1) + 1
        bucket = "liked_docs" if liked else "skipped_docs"
        self.brain.setdefault(bucket, []).append(tokens[:40])

    def _tfidf_vec(self, tokens: list[str]) -> dict[str, float]:
        if not tokens:
            return {}
        tf = Counter(tokens)
        n_docs = max(1, int(self.brain.get("total_docs") or 1))
        df = self.brain.get("doc_freq") or {}
        vec = {}
        for tok, cnt in tf.items():
            idf = math.log((n_docs + 1) / (int(df.get(tok, 0)) + 1)) + 1.0
            vec[tok] = (cnt / len(tokens)) * idf
        return vec

    @staticmethod
    def _cosine(v1: dict[str, float], v2: dict[str, float]) -> float:
        if not v1 or not v2:
            return 0.0
        common = set(v1.keys()) & set(v2.keys())
        if not common:
            return 0.0
        dot = sum(v1[k] * v2[k] for k in common)
        n1 = math.sqrt(sum(x * x for x in v1.values()))
        n2 = math.sqrt(sum(x * x for x in v2.values()))
        return dot / (n1 * n2) if n1 > 0 and n2 > 0 else 0.0

    def semantic_preference_score(self, text: str) -> float:
        cand_vec = self._tfidf_vec(tokenize(text))
        if not cand_vec:
            return 0.0
        liked_docs = self.brain.get("liked_docs") or []
        skipped_docs = self.brain.get("skipped_docs") or []

        like_sim = max((self._cosine(cand_vec, self._tfidf_vec(d)) for d in liked_docs), default=0.0)
        skip_sim = max((self._cosine(cand_vec, self._tfidf_vec(d)) for d in skipped_docs), default=0.0)
        return round(like_sim - 0.85 * skip_sim, 4)

    def score_candidate(self, features: list[str], text: str, avoid_text: str = "") -> tuple[float, int]:
        sem = self.semantic_preference_score(text)
        ucb = self.ucb_score(features, semantic_prior=sem)
        mmr_penalty = 0.0
        if avoid_text:
            v_cand = self._tfidf_vec(tokenize(text))
            v_avoid = self._tfidf_vec(tokenize(avoid_text))
            mmr_penalty = 0.45 * self._cosine(v_cand, v_avoid)
        raw = 0.65 * ucb + 0.35 * (sem + 1.0) - mmr_penalty
        conf = int(max(55, min(98, round(50 + 45 * (1 / (1 + math.exp(-1.1 * (raw - 0.7))))))))
        return round(raw, 4), conf

    def learn_markov(self, text: str) -> None:
        words = re.findall(r"[\u0600-\u06FF]{2,}", text or "")
        if len(words) < 3:
            return
        mc = self.brain.setdefault("markov_ar", {})
        for i in range(len(words) - 1):
            w1, w2 = words[i], words[i + 1]
            nxt = mc.setdefault(w1, [])
            if w2 not in nxt and len(nxt) < 8:
                nxt.append(w2)
        if len(mc) > 1500:
            for old_k in list(mc.keys())[: len(mc) - 1500]:
                del mc[old_k]

    def deduce_grounded_arabic(
        self,
        item_ar: str,
        function_ar: str,
        scope: str,
        wiki_ar: str,
        relation: str,
        confidence_pct: int,
    ) -> str:
        if wiki_ar:
            self.learn_markov(wiki_ar)
            self.save()

        wiki_low = (wiki_ar or "").lower()
        fn_low = (function_ar or "").lower()
        overlap = set(tokenize(wiki_low)) & set(tokenize(fn_low))
        is_direct_extension = len(overlap) >= 2

        mode_label = (
            "تطوير مباشر لوظيفة العنصر في Minecraft Wiki"
            if is_direct_extension
            else "تحريف فيزيائي مرح (Twist) يخرج عن وظيفته المعتادة"
        )

        if relation == "danger":
            angle = "بما أن الويكي يصنّفه كعنصر يحمل خطراً أو أسراً للقرويين، تحويله إلى ميكانيك تحكّم ذكي يعطي اللاعب لحظات حماسية وخطرة في السرفايفل."
        elif relation == "self":
            angle = "لأن الفكرة تمسّ القرويين مباشرة، فهي تفتح باباً لتفاعلات اجتماعية غير مستهلكة داخل القرى."
        elif relation == "village_useful":
            angle = "بما أنه عنصر قروي نافع أصلاً، فهذه الإضافة ترفع قيمته طوال اللعب دون كسر توازن Vanilla."
        else:
            angle = "تمنح عنصراً مهملاً دوراً بصرياً وعملياً واضحاً من أول ثانية — مثالية للعب السريع ومقاطع Shorts."

        impl = (
            "التنفيذ خفيف جداً عبر Event واحد بدون بلوكات زائدة أو تعقيد."
            if scope == "خفيف"
            else "يُنفّذ بنظام تفاعل متوسط مع إعداد Config بسيط لحفظ توازن السرفايفل."
        )
        return f"هذه الفكرة «{mode_label}» لعنصر {item_ar}: {angle} {impl} (ثقة VillagerAI المحلي: `{confidence_pct}%`)."


_SINGLETON: VillagerAI | None = None


def get_ai() -> VillagerAI:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = VillagerAI()
    return _SINGLETON
