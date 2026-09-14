"""Universal Multi-Domain Semantic & Problem-to-Solution Reasoner.

Maps user symptoms, mechanical problems, and work hazards into target specialties,
car parts, safety equipment, or exact product categories with smart triage questions.
"""

from functools import lru_cache
import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..core.config import settings
from .gemini_service import gemini_service

logger = logging.getLogger("holycow.domain_reasoner")


# Built-in fast taxonomy mappings for instantaneous offline matching
MEDICAL_SYMPTOM_MAP = {
    # Hand / Wrist / Arm
    "יד": ["אורתופד כף יד", "כירורג כף יד", "אורתופדיה", "כף יד", "תעלה קרפלית", "שורש כף היד"],
    "כף יד": ["אורתופד כף יד", "כירורג כף יד", "אורתופדיה", "תעלה קרפלית"],
    "שורש כף היד": ["אורתופד כף יד", "כירורג כף יד", "אורתופדיה"],
    "מרפק": ["אורתופד גפה עליונה", "אורתופדיה", "מרפק טניס"],
    "כתף": ["אורתופד כתף", "אורתופדיה", "פיזיותרפיה"],
    
    # Back / Spine / Neck
    "גב": ["אורתופד גב ועמוד שדרה", "נוירוכירורג עמוד שדרה", "אורתופדיה", "פריצת דיסק", "בלט דיסק"],
    "עמוד שדרה": ["אורתופד עמוד שדרה", "נוירוכירורגיה"],
    "צוואר": ["אורתופד עמוד שדרה צווארי", "נוירולוגיה", "אורתופדיה"],
    
    # Legs / Knee / Foot
    "ברך": ["אורתופד ברך", "אורתופדיה", "רצועה צולבת", "מניסקוס", "שחיקת סחוס"],
    "רגל": ["אורתופדיה", "אורתופד כף רגל", "כלי דם"],
    "קרסול": ["אורתופד כף רגל וקרסול", "אורתופדיה"],
    "כף רגל": ["אורתופד כף רגל", "פודיאטור", "אורתופדיה", "דורבן"],
    
    # Head / Eyes / ENT / Skin
    "עיניים": ["רופא עיניים", "אופתלמולוגיה", "קרנית", "רשתית", "קטרקט"],
    "עין": ["רופא עיניים", "אופתלמולוגיה"],
    "ראייה": ["רופא עיניים", "אופטומטריסט"],
    "אוזניים": ["רופא אף אוזן גרון", "אאג", "אודיולוגיה", "שמיעה"],
    "אף": ["רופא אף אוזן גרון", "אאג", "סינוסים"],
    "גרון": ["רופא אף אוזן גרון", "אאג"],
    "עור": ["רופא עור ומין", "דרמטולוגיה", "פסוריאזיס", "אקזמה", "נקודות חן"],
    "בטן": ["גסטרואנטרולוג", "כירורגיה כללית", "גסטרו"],
    "לב": ["קרדיולוג", "קרדיולוגיה", "רופא לב", "הפרעות קצב"],
    "סחרחורת": ["נוירולוג", "רופא אף אוזן גרון", "ורטיגו"],
    "שיניים": ["רופא שיניים", "כירורג פה ולסת", "אורתודונט"],
    "ילדים": ["רופא ילדים", "פדיאטריה"],
    "נשים": ["רופא נשים", "גינקולוג", "מיילדות"],
}

AUTOMOTIVE_PROBLEM_MAP = {
    # Brakes
    "חריקות בבלימה": ["רפידות בלם", "צלחות בלם", "דיסקים", "קליפר", "נוזל בלמים", "Brake Pads"],
    "חריקות": ["רפידות בלם", "צלחות בלם", "בולמי זעזועים"],
    "בלימה": ["רפידות בלם", "צלחות בלם", "משאבת בלם מרכזית"],
    "בלם": ["רפידות בלם", "צלחות בלם", "קליפר"],
    "בלמים": ["רפידות בלם", "צלחות בלם", "קליפר"],
    "דוושת בלם": ["נוזל בלמים", "משאבת בלם", "צינורות בלם"],
    "ברקס": ["רפידות בלם", "צלחות בלם", "קליפר"],
    "ברקסים": ["רפידות בלם", "צלחות בלם", "קליפר"],
    
    # Engine / Cooling
    "מתחמם": ["רדיאטור", "תרמוסטט", "משאבת מים", "נוזל קירור", "מאוורר רדיאטור", "פלאנג' מים"],
    "חום מנוע": ["רדיאטור", "תרמוסטט", "משאבת מים", "נוזל קירור"],
    "לא מניע": ["מצבר", "סטרטר", "מתנע", "אלטרנטור", "משאבת דלק", "פלאגים", "מצתים"],
    "נורת מנוע": ["סורק תקלות OBD2", "חיישן חמצן למדא", "סליל הצתה", "מצתים"],
    "עשן לבן": ["אטם ראש מנוע", "נוזל קירור"],
    "עשן שחור": ["מזרקי דלק", "אינג'קטורים", "מסנן אוויר"],
    
    # Suspension / Steering
    "רעידות בהגה": ["איזון גלגלים", "צלחות בלם", "תפוחי הגה", "משולשים", "בולמי זעזועים"],
    "דפיקות בנסיעה": ["בולמי זעזועים", "כריות בולם", "מוט מייצב", "ציריות"],
    "הגה קשה": ["משאבת הגה כוח", "שמן הגה", "מסרק הגה"],
    
    # Electrical / Lighting
    "פנסים": ["נורות רכב H7", "פנסי חזית", "פנסים אחוריים", "נורות LED"],
    "מזגן לא מקרר": ["מדחס מזגן", "גז מזגן R134a", "מעבה מזגן", "פילטר מזגן"],
}

SAFETY_HAZARD_MAP = {
    "חשמל חי": ["מנעול בטיחות דיאלקטרי", "כפפות מבודדות 1000V", "נעלי בטיחות ESD", "מבודד חשמלי"],
    "חשמלאי": ["מנעול דיאלקטרי", "שלט אזהרה חשמל", "כפפות מבודדות", "Lockout Padlock"],
    "גובה": ["רתמת בטיחות", "חבל מיקום", "בולם נפילה", "טבעת קרבינה", "קסדת בטיחות"],
    "נפילה": ["רתמת בטיחות", "קו חיים", "בולם נפילה"],
    "כימיקלים": ["כפפות ניטריל עמידות כימיקלים", "משקפי מגן אטומים", "מסכת נשימה כימית", "חליפת מגן"],
    "רעש": ["אוזניות מגן רעש", "אטמי אוזניים SNR 35dB"],
    "אבק": ["מסכת אבק FFP2", "מסכת נשימה FFP3", "משקפי מגן"],
}


class DomainReasoningResult:
    def __init__(
        self,
        domain: str,
        detected_entities: List[str],
        expanded_keywords: List[str],
        recommended_question: str,
        reasoning: str,
        confidence: float,
    ) -> None:
        self.domain = domain
        self.detected_entities = detected_entities
        self.expanded_keywords = expanded_keywords
        self.recommended_question = recommended_question
        self.reasoning = reasoning
        self.confidence = confidence

    def to_dict(self) -> Dict[str, Any]:
        return {
            "domain": self.domain,
            "detected_entities": self.detected_entities,
            "expanded_keywords": self.expanded_keywords,
            "recommended_question": self.recommended_question,
            "reasoning": self.reasoning,
            "confidence": self.confidence,
        }


class DomainReasoner:
    """Intelligent multi-domain intent reasoning & problem-to-solution engine."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._learning: Dict[str, threading.Thread] = {}

    def reason_query(self, user_query: str, domain_hint: Optional[str] = None,
                     company_id: Optional[str] = None) -> DomainReasoningResult:
        clean = str(user_query or "").strip().lower()
        if not clean:
            return DomainReasoningResult(
                domain="general",
                detected_entities=[],
                expanded_keywords=[],
                recommended_question="במה אוכל לסייע לך היום?",
                reasoning="Empty query",
                confidence=1.0,
            )

        # 1. Fast Offline Taxonomy Matching
        offline_res = self._match_offline_taxonomy(clean, domain_hint)
        if offline_res and offline_res.confidence >= 0.75:
            return offline_res

        # 2. What the online model already taught us about this question.
        learned = self._learned(company_id, clean, domain_hint)
        if learned:
            return learned

        # 3. Learn it in the background. Waiting here held every question the taxonomy
        #    does not know -- "כמה עולה מנוי" -- for up to 8 seconds: the whole MCP
        #    answer took ~8.3 s, of which the search was 0.05-0.35 s, and the result was
        #    thrown away so the next customer waited again.
        self._learn_in_background(user_query, clean, domain_hint, company_id)

        return offline_res or DomainReasoningResult(
            domain="general",
            detected_entities=[],
            expanded_keywords=clean.split(),
            recommended_question="תוכל לפרט בבקשה עוד פרטים על המוצר או השירות המבוקש?",
            reasoning="Default fallback",
            confidence=0.5,
        )

    def _match_offline_taxonomy(self, query: str, domain_hint: Optional[str] = None) -> Optional[DomainReasoningResult]:
        raw_tokens = re.findall(r"[\w\d]+", query.lower())
        tokens = set(raw_tokens)
        for t in raw_tokens:
            if len(t) > 3 and t[0] in ("ב", "כ", "ל", "מ", "ש", "ה", "ו"):
                tokens.add(t[1:])
            if len(t) > 4 and t[:2] in ("וה", "וב", "וכ", "ול", "ומ", "וש"):
                tokens.add(t[2:])

        # 1. Automotive Score
        auto_matches = []
        auto_score = 0
        auto_keywords = {"רכב", "אוטו", "מוסך", "בלם", "ברקס", "ברקסים", "מנוע", "הגה", "מתחמם", "נסיעה", "מצבר", "פנסי", "פנסים", "גלגלים", "צמיגים"}
        for kw in auto_keywords:
            if kw in tokens:
                auto_score += 2
        for problem, parts in AUTOMOTIVE_PROBLEM_MAP.items():
            prob_tokens = set(re.findall(r"[\w\d]+", problem.lower()))
            if problem in query or prob_tokens.issubset(tokens) or (len(prob_tokens) == 1 and bool(prob_tokens & tokens)):
                auto_matches.extend(parts)
                auto_score += 3

        # 2. Safety / Industrial Score
        safety_matches = []
        safety_score = 0
        safety_keywords = {"בטיחות", "מיגון", "חשמל", "חשמלאי", "גובה", "נפילה", "רתמה", "מנעול", "קסדה", "כימיקלים", "דיאלקטרי"}
        for kw in safety_keywords:
            if kw in tokens:
                safety_score += 2
        for hazard, gear in SAFETY_HAZARD_MAP.items():
            haz_tokens = set(re.findall(r"[\w\d]+", hazard.lower()))
            if hazard in query or haz_tokens.issubset(tokens) or (len(haz_tokens) == 1 and bool(haz_tokens & tokens)):
                safety_matches.extend(gear)
                safety_score += 3

        # 3. Medical Score
        medical_matches = []
        medical_score = 0
        medical_keywords = {"כואב", "כאב", "כאבים", "רופא", "רופאה", "מרפאה", "תור", "מומחה", "אורתופד", "עיניים", "שיניים", "סחרחורת", "בטן", "גב"}
        for kw in medical_keywords:
            if kw in tokens:
                medical_score += 2
        for symptom, specs in MEDICAL_SYMPTOM_MAP.items():
            symp_tokens = set(re.findall(r"[\w\d]+", symptom.lower()))
            if symptom in query or symp_tokens.issubset(tokens):
                medical_matches.extend(specs)
                medical_score += 3

        # Apply domain hint if provided
        if domain_hint == "medical":
            medical_score += 5
        elif domain_hint == "auto":
            auto_score += 5
        elif domain_hint == "safety":
            safety_score += 5

        # Pick the domain with highest score
        scores = [
            (auto_score, "automotive", auto_matches),
            (safety_score, "safety", safety_matches),
            (medical_score, "medical", medical_matches),
        ]
        scores.sort(key=lambda x: x[0], reverse=True)
        top_score, top_domain, top_matches = scores[0]

        if top_score <= 0:
            return None

        entities = list(dict.fromkeys(top_matches))

        if top_domain == "medical":
            top_spec = entities[0] if entities else "רופא מומחה"
            return DomainReasoningResult(
                domain="medical",
                detected_entities=entities[:5],
                expanded_keywords=entities[:8] + ["רופא", "מרפאה", "מומחה"],
                recommended_question=f"האם תרצה לקבוע תור ל-{top_spec}? באיזה אזור בארץ נוח לך להגיע?",
                reasoning=f"זוהו תסמינים המעידים על צורך בייעוץ רפואי בתחום: {top_spec}",
                confidence=0.9,
            )
        elif top_domain == "automotive":
            top_part = entities[0] if entities else "חלקי חילוף לרכב"
            return DomainReasoningResult(
                domain="automotive",
                detected_entities=entities[:5],
                expanded_keywords=entities[:8] + ["רכב", "חלקי חילוף", "מק\"ט"],
                recommended_question=f"נראה שהבעיה קשורה ל-{top_part}. מה יצרן הרכב, הדגם ושנת הייצור שלך?",
                reasoning=f"זוהתה תקלה במערכות הרכב המכוונת לחלקים: {', '.join(entities[:3]) if entities else top_part}",
                confidence=0.9,
            )
        elif top_domain == "safety":
            top_gear = entities[0] if entities else "ציוד מיגון ובטיחות"
            return DomainReasoningResult(
                domain="safety",
                detected_entities=entities[:5],
                expanded_keywords=entities[:8] + ["בטיחות", "תקן", "מיגון"],
                recommended_question=f"עבור סביבת עבודה זו נדרש {top_gear}. האם יש דרישה לתקן ספציפי או מידה מבוקשת?",
                reasoning=f"זוהה תרחיש עבודה הדורש ציוד בטיחות: {', '.join(entities[:3]) if entities else top_gear}",
                confidence=0.9,
            )

        return None

    # ── Learned reasoning ─────────────────────────────────────────────────────

    def _store_path(self, company_id: Optional[str]) -> Path:
        cid = str(company_id or "").strip().lower()
        name = hashlib.sha256(cid.encode()).hexdigest() if cid else "global"
        return Path(settings.STATE_ROOT) / "domain_reasoning" / f"{name}.json"

    @staticmethod
    def _key(clean: str, domain_hint: Optional[str]) -> str:
        return f"{domain_hint or ''}|{re.sub(r'\s+', ' ', clean)}"

    def _load(self, company_id: Optional[str]) -> Dict[str, Any]:
        try:
            data = json.loads(self._store_path(company_id).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _learned(self, company_id: Optional[str], clean: str, domain_hint: Optional[str]) -> Optional[DomainReasoningResult]:
        entry = self._load(company_id).get(self._key(clean, domain_hint))
        if not isinstance(entry, dict):
            return None
        return DomainReasoningResult(
            domain=str(entry.get("domain") or "general"),
            detected_entities=list(entry.get("detected_entities") or []),
            expanded_keywords=list(entry.get("expanded_keywords") or []),
            recommended_question=str(entry.get("recommended_question") or "כיצד אוכל לדייק עבורך?"),
            reasoning=str(entry.get("reasoning") or "Learned from the online model"),
            confidence=float(entry.get("confidence") or 0.95),
        )

    def _save(self, company_id: Optional[str], key: str, result: DomainReasoningResult) -> None:
        with self._lock:
            store = self._load(company_id)
            store[key] = {**result.to_dict(), "learned_at": int(time.time())}
            while len(store) > 2000:
                del store[next(iter(store))]
            path = self._store_path(company_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)

    def _learn_in_background(self, user_query: str, clean: str, domain_hint: Optional[str], company_id: Optional[str]) -> None:
        if not gemini_service.get_api_key():
            return
        key = self._key(clean, domain_hint)
        running_key = f"{str(company_id or '').strip().lower()}|{key}"

        def learn() -> None:
            from .query_learning import company_scope, learn_once
            scope = company_scope.set(str(company_id or "").strip().lower())
            try:
                # Same per-company budget and failure backoff as search query learning.
                result = learn_once(f"domain:{key}", lambda _query: self._reason_with_gemini(user_query, domain_hint))
            finally:
                company_scope.reset(scope)
            if result is not None:
                try:
                    self._save(company_id, key, result)
                except Exception as exc:
                    logger.warning("Could not keep learned domain reasoning: %s", exc)

        with self._lock:
            current = self._learning.get(running_key)
            if current is not None and current.is_alive():
                return
            if len(self._learning) > 200:
                self._learning = {k: t for k, t in self._learning.items() if t.is_alive()}
            thread = threading.Thread(target=learn, name="domain-reasoning-learn", daemon=True)
            self._learning[running_key] = thread
        thread.start()

    def wait_for_learning(self, timeout: float = 10.0) -> None:
        """Block until background learning finishes. For tests and scripts only."""
        for thread in list(self._learning.values()):
            thread.join(timeout)

    def _reason_with_gemini(self, user_query: str, domain_hint: Optional[str] = None) -> Optional[DomainReasoningResult]:
        key = gemini_service.get_api_key()
        if not key:
            return None

        prompt = f"""
You are the HOLYCOW Universal Domain Reasoner & Intent Classifier AI.
Analyze the user's requirement / problem / symptom statement and extract structured triage information.

User Statement: "{user_query}"
Domain Hint: "{domain_hint or 'None'}"

Return ONLY a valid JSON object matching this schema:
{{
  "domain": "medical | automotive | safety | consumer | general",
  "identified_problem": "Brief summary of user pain/symptom/need",
  "target_entities": ["List of 2-5 best matching specialist types (e.g. 'אורתופד כף יד'), car parts (e.g. 'רפידות בלם'), or product categories"],
  "expanded_search_terms": ["List of 5-8 relevant search terms and synonyms for dense vector search"],
  "recommended_triage_question": "A polite, smart follow-up question in Hebrew for the chatbot to ask the customer to pinpoint the exact doctor/part/SKU",
  "reasoning": "Brief explanation of why these entities match the user statement"
}}
"""
        try:
            model = settings.GEMINI_MODEL or "gemini-3.8-flash"
            import httpx
            with httpx.Client(timeout=8.0) as client:
                endpoint = f"{gemini_service.base_url}/{model}:generateContent?key={key}"
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
                }
                resp = client.post(endpoint, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates", [])
                    if candidates:
                        raw_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                        clean_json = re.sub(r"^```(?:json)?\s*", "", raw_text.strip())
                        clean_json = re.sub(r"\s*```$", "", clean_json)
                        parsed = json.loads(clean_json)

                        return DomainReasoningResult(
                            domain=parsed.get("domain", "general"),
                            detected_entities=parsed.get("target_entities", []),
                            expanded_keywords=parsed.get("expanded_search_terms", []),
                            recommended_question=parsed.get("recommended_triage_question", "כיצד אוכל לדייק עבורך?"),
                            reasoning=parsed.get("reasoning", "Gemini zero-shot analysis"),
                            confidence=0.95,
                        )
        except Exception as exc:
            logger.debug("Gemini zero-shot domain reasoning skipped: %s", exc)

        return None


domain_reasoner = DomainReasoner()
