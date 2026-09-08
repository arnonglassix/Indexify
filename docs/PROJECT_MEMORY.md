# זיכרון הפרויקט וחלוקת העבודה

עודכן: 2026-09-08 — Docker שוחזר; PostgreSQL אמיתי ב-Docker אומת מקצה-לקצה; תוקנו באגים בפרודקשן ונוספו יכולות. הסטטוס המפורט של הסשן הזה למטה, ואחריו סשן 2026-09-07.

## סשן 2026-09-08 — Docker חי, תיקוני פרודקשן, כיול

**סביבת ההרצה הנוכחית (חשוב להמשך):** ה-DB רץ ב-Docker (`gamida-pgvector-1`, PostgreSQL 16.15 + pgvector 0.8.6). ה-**backend רץ מקומית** (uvicorn, הקוד הנוכחי המתוקן) על 127.0.0.1:8777 מול ה-DB ב-Docker, לא בקונטיינר — כי image ה-backend בקונטיינר ישן (Sep-3) ו-C: צפוף (~4GB) מכדי לבצע rebuild עם Playwright. הרצה: `DATABASE_URL=postgresql://holycow:holycow_secret@127.0.0.1:5432/holycow_index RETRIEVAL_REQUIRE_API_KEY=false RETRIEVAL_SUPER_ADMIN_KEYS=holycow-local-2026 HOLYCOW_MODEL_CACHE=state/models python -m uvicorn backend.app:app --port 8777`. הפורטל מוגש מ-`scripts/admin-portal/dist` (נבנה מחדש). **מפתח מפעיל לבדיקות מקומיות: `holycow-local-2026`** (רק לבדיקות; לא סוד אמיתי). לפריסה יציבה: הוסף חריגת ESET ואז `docker compose up -d --build`.

**Docker — שוחזר (הבאג פתור, ראה auto-memory):** הקריסה על AF_UNIX socket נגרמת מ-**ESET Security** שמשחית קבצי socket טריים (`Docker\run`, `docker-secrets-engine`). reboot לבדו לא מספיק. שחזור: עצירת Docker+`wsl --shutdown` → rename התיקיות התקועות הצידה → הפעלה מחדש. הפתרון הקבוע (פעולת המשתמש): חריגת ESET ל-`%LOCALAPPDATA%\Docker` ו-`docker-secrets-engine`. הקונטיינרים ב-`restart: unless-stopped` חוזרים אוטומטית.

**אומת מול Docker/PG אמיתי:** `/health` `pgvector_connected:true`; חיפוש היברידי (מק"ט מדויק 100, PGVector סמנטי %, GIN); MCP (initialize/tools/list/tools/call); בידוד חברות; `tests/integration` 3/3 מול pgvector; pg_dump→restore (ספירות+pgvector+HNSW שורדים). גם **פיילוט סחיבה בסימולציה** (אתר-ספק מזויף → מנוע סחיבה אמיתי → publish → ingest ל-DB → חיפוש) עבד. רשת יוצאת **עובדת** כאן (bradyid.com נגיש) — סחיבה חיה אפשרית.

**נתונים:** נטענו לחברת BUG כל 41 המוצרים שלה מ-`out_catalogs/companies/bug` (bambulab 5 + roborock 36) ל-DB; gamida=626.

**תיקונים/יכולות שנוספו (commits):**
- `3a4d84c` — Gemini query-understanding עובד עם **gemini-3.8-flash** (thinkingBudget=0, maxOutputTokens=1024, פרסינג עמיד, timeout 8s). ברירת המחדל של המודל עודכנה ל-3.8-flash בקוד וב-`state/ai_config.json`.
- `204513c` — סף ה-Gemini fallback ניתן להגדרה: `RETRIEVAL_GEMINI_FALLBACK_MIN_SCORE` (ברירת מחדל 30; היה 20 קשיח).
- `b535a37` — **תיקון 401 בחיפוש:** מפתח לא-תקין בקטלוג נופל ל-anonymous (כשאין דרישת מפתח) במקום 401; ניהול נשאר קפדני. (הבעיה: מפתח ישן ב-localStorage מסשן קונטיינר קודם.)
- `29126f8` — **תיקון עצירת סחיבה:** `stop_crawl` מסלים (דגל→terminate→kill) במקום דגל-רך בלבד; cancel עוצר תוך ~5ש'.
- `c9f70ef` — כפתור **"כייל מחדש"** לכל שורת אינדקס בפורטל (AI probe→apply לאינדקס בודד).
- `290cd85` — מסמך אפיון Word: `docs/HOLYCOW_Architecture_Spec.docx`.

**כיול (calibration):** קיים מזמן — (1) אוטומטי: `pipeline/crawler/engine.py` auto-heal כשסחיבה מחזירה 0 מוצרים או כיסוי<60% (דרך Gemini, אם AUTO_HEAL דלוק) → מסמן needs_recrawl; (2) ידני בעורך "כייל ושמור"; (3) חדש: "כייל מחדש" לכל שורה. אומת חי על Nightstick (recipe נוצר ונשמר). **Brady = Dirxion flipbook** — מקור קשה, ייתכן 0 מוצרים גם עם כיול (מגבלת מקור, לא באג).

**עיצוב מחדש של הפורטל (UI 2028) — יושם בקוד, רוחבי (2026-09-08):** בחירת המשתמש הייתה כיוון בהיר «Embossed» (נאומורפי) בהשראת embossed + electric border animation. יושם על כל המסכים דרך `scripts/admin-portal/src/index.css` (בלוק theme מוסף בסוף: tokens + מחלקות משותפות) — רקע שטוח `#e7ebf0`, משטחים מובלטים (צללים כפולים), inputs/ניווט-פעיל שקועים (inset), border חשמלי מונפש (conic-gradient מסתובב cyan→indigo, @property/mask) על כפתורים ראשיים. **תפריט אורגן מחדש לפי מסע העבודה**: סקירה → בניית הקטלוג (אינדקסים, סחיבה) → שימוש בקטלוג (חיפוש, Glassix) → ניהול (צוות) — ב-`Sidebar.tsx`. **כל האמוג'י הוסרו מהפרויקט** (כולל i18n ומסך כניסה) והוחלפו בסט **איקוני SVG חד-צבעיים** ב-`src/components/icons.tsx` (`<Icon name=..>`, currentColor). commits: `0fb1212`,`22d93d0`,`af26b72`,`948b406`,`b0d99ad`,`cefcba7`,`fd62315`. tsc+eslint+build ירוקים. הערה: הפורטל מוגש מ-`dist` (build מחדש אחרי כל שינוי); בדפדפן ה-in-app צריך cache-bust (`?v=`) לראות build חדש. ל-Docker image: `docker compose up -d --build` יצרוב.

## מצב מחייב להמשך

**כל עבודת הקוד לשלבי התכנית הושלמה ואומתה מקומית: pytest עובר (כיסוי 65.77%, סף 60%), eslint נקי (0 אזהרות), tsc+vite build, ו-Playwright e2e (4 עוברות, desktop+mobile RTL). בדיקות ה-PostgreSQL (`tests/integration`) מדלגות מקומית ורצות ב-CI מול pgvector אמיתי. מה שנותר הוא ריצה מול סביבת יעד חיה בלבד (פיילוט סחיבה, Glassix חי, Docker במכונה זו, גיבוי/שחזור PG בפועל) — לא חוסם קוד.**

## הושלם ואומת בסשן 2026-09-07 (commit `49f876a`, 78 קבצים)

- **אבטחה — סגירת הפערים שסומנו קריטיים:** WebSocket הלוגים דורש handshake `authenticate` כהודעה ראשונה, מגביל לתפקידי מפעיל/מנהל-חברה, מבדד לוגים לפי חברה, ומאמת מחדש בכל tick (מפתח שנשלל מנתק). נתיבי `products` מבדדים לפי `request.state.company_id` גם במסד וגם באינדקס המקומי. נוסף `backend/core/http_safety` (fetch בטוח מ-SSRF: DNS pinning, בדיקת redirect origin, גוף חסום, שומר דפדפן Playwright) — מחובר ל-crawler/vendor/ai_crawler. נוסף `backend/core/audit` (יומן append-only לנתיבי ניהול/שינוי).
- **אמינות/תפוקה:** `crawler_process` — lease עם נעילת OS ששורד יציאת ה-API-parent + קובץ בעלים ל-PID ל-watchdog/התאוששות. `pipeline/crawler/page_cache` — סחיבה מצטברת שמשתמשת מחדש בפירוק רק כשהתוכן וטביעת האצבע של ה-parser/recipe לא השתנו, עם בקשות מותנות ETag/Last-Modified. `telemetry` — p95 להשהיית חיפוש וספירת ריקים/שגיאות, נחשף ב-`/v1/admin/metrics` (מפעיל בלבד).
- **חיפוש/ממשק/CI:** `query_learning` — למידה מקומית חסומה ומבודדת-חברה עם admission מקוון. רכיבי פורטל `CrawlStatus` (שלב/נאספו/זמינים/גרסה, נסה-שוב/בטל) ו-`CompanyLearning` (צפייה + תיקון פירוש שאילתה). CI מריץ lint (`--max-warnings 0`)+build+e2e (desktop/mobile RTL) ו-job PostgreSQL אמיתי ל-`tests/integration`.
- **כלי פיילוט Phase 4 מוכנים (טרם הורצו חי):** `scripts/run_catalog_pilot.py` — פיילוט סחיבה חסום, קורא-בלבד, מכבד robots, מודד איכות ו**לא מפרסם**. `scripts/audit_catalogs.py` — ביקורת קטלוגים קיימים.

**נותר חסום-סביבה בלבד (לא קוד):** הרצת `run_catalog_pilot.py` מול מקורות גמידה חיים ומדידת תפוקה בפועל, חיבור Glassix חי מקצה-לקצה, הרצת Docker במכונה זו (Docker Desktop נכשל על AF_UNIX — reboot), וגיבוי/שחזור PostgreSQL בפועל.

## מצב קודם (2026-09-06)

הקוד מנוהל כעת ב-Git (אותחל בחידוש). היסטוריה: `36e8d54` קו בסיס של העבודה החלקית, ואחריו commits עם השלמות מאומתות. אין צורך לחזור על הגיבוי/הסקירה שכבר בוצעו.

התכנית המלאה: [development-plan.md](development-plan.md). תפעול/גיבוי/שחזור: [OPERATIONS.md](OPERATIONS.md). הזיכרון הוותיק: `../.cursor/rules/completed-work.mdc`. במקרה של סתירה, מסמך זה מעודכן יותר.

## מה הושלם ואומת בחידוש (2026-09-06)

- **Git**: אותחל מאגר; קו בסיס + שני commits של השלמות. `.env` אינו במעקב.
- **אמינות (שלב 3)**: הטעינה קוראת מגרסת ה-staging החיה; `publish_run` מקדם לגרסה פעילה אטומית רק לאחר commit מוצלח למסד — כשל/חלקי שומר את הגרסה התקינה האחרונה. שער exit-code קפדני (None/שונה מ-0 אינו הצלחה ואינו מפרסם). טעינה ידנית עוברת דרך staging ומתפרסמת אטומית. טריגר לחברה ללא אינדקסים הוא תוצאה מבוקרת (`blocked`) במקום 500.
- **אבטחה (שלב 2)**: ל-WebSocket של הלוגים נוסף handshake אימות ברמת מפעיל. הורדת קבצי קטלוג לחברה מגישה את הגרסה הפעילה (`active_company_dir`). `extra_args` מסונן מ-`--out`/`--control-dir` למניעת עקיפת בידוד. נוספו בדיקות דחיית גישה אנונימית ובידוד בין חברות.
- **ממשק (שלב 6)**: כל קריאות ה-AI שולחות כותרות אימות; call sites ב-SmartAiCrawler תוקנו; מחלקות CSS חסרות נוספו; `dist` נבנה מחדש (tsc+vite עוברים). `get_company_status` מחזיר `phase/error/collected_products/searchable_products/active_catalog_version/catalog_available`, ו-CompanyOverview מציג שלב עבודה, נאספו/זמינים לחיפוש, גרסה פעילה ובאנר שגיאה.
- **חיפוש (שלב 5, חלקי)**: מאגר שאילתות במסלול האינדקס-בזיכרון מוכיח התאמת מק"ט מדויקת, שאילתה בעברית, בידוד חברה ומקרה חוסר. בדיקת מסד חי ו-Glassix מקצה-לקצה עדיין מותנות בזמינות.
- **CI**: נוסף job לבניית הפורטל (typecheck+build) לצד בדיקות Python (3.12).

- **מסלול מסד הנתונים אומת מקצה לקצה עם PostgreSQL אמיתי** (16.2 + pgvector 0.6.2). מאחר שאין Docker/מסד מותקן, השתמשתי ב-`pgserver` (Postgres+pgvector עצמאי ב-pip) להוכחה: יצירת סכימה+HNSW אוטומטית, טעינת גמידה (78) ו-bug (6) למסד, חיפוש וקטורי היברידי דרך HTTP, בידוד חברות, MCP מאומת עם מפתח חברה, ושרשרת manual-ingest שמפרסמת גרסה ומכניסה למסד. תוקן באג פריסה: `bootstrap_existing_catalogs` טוען קטלוגים למסד ריק לפי ספירת שורות בפועל (לא רק לפי `mcp_ready_at`), כך שגם שרת חדש עם `state` משוחזר מתמלא באתחול.
- **Docker מוכן לפריסה לשרת**: הפרופיל הדיפולטי = `holycow-backend` (פורטל צרוב ב-`/portal/`) + `pgvector`; הפורטל העצמאי הועבר לפרופיל `dev`; נוספו env passthrough ל-`RETRIEVAL_SUPER_ADMIN_KEYS/CORS_ORIGINS/DISABLE_AUTOMATION`. `docker compose config` תקין. `.env.example` ו-[OPERATIONS.md](OPERATIONS.md) כוללים מדריך פריסה והעברה לשרת חדש. הרצה מקומית ללא Docker: `scripts/run_local.py` (+`requirements-local.txt`).

**עדיין חסום בסביבה זו / לא בוצע**: הרצת Docker בפועל במכונה זו (Docker Desktop נכשל על באג AF_UNIX socket — נדרש reboot; קבצי ה-socket התקועים פונו; שרת Linux לא מושפע). פיילוט סחיבה חי מול מקורות גמידה ומדידת תפוקה (שלב 4), בדיקת דפדפן e2e, וחיבור Glassix חי — דורשים רשת/סביבת יעד. Dirxion נשאר שלב מאוחר.

## צוות וסמכויות

| תפקיד | שם הסוכן הקנוני | אחריות ובעלות |
| --- | --- | --- |
| מנהל הפרויקט | `/root` | תיאום ואינטגרציה, סביבה וגיבוי, בידוד בדיקות, הגדרות, מדדי איכות, הערכת חיפוש ותיעוד |
| אבטחה | `/root/security` | `backend/core/security.py`, נתיבי API, הגנת היישום, הרשאות ובידוד חברות ובדיקות אבטחה |
| אמינות | `/root/reliability` | אוטומציה ותור עמיד, סחיבה לגרסאות זמניות, פרסום קטלוג וטעינה למסד, בדיקות כשל |
| ממשק ושחרור | `/root/portal_ci` | `scripts/admin-portal`, מצבי תפעול וכניסה, בדיקות דפדפן, בנייה ו-CI |

כל שלושת הסוכנים הופסקו ונדרשו לסכם בלבד. הם עבדו באותה תיקיית עבודה, ללא ענפים או worktrees נפרדים. אין ליצור שלושה פרויקטים חדשים. בהמשך אפשר לחדש את אותם הסוכנים אם הם עדיין זמינים; אחרת ליצור מחליפים לפי חלוקה זו. לא נבחרו עבורם דגמים נפרדים; הם ירשו את הגדרות הסוכן הראשי.

הסכמות למניעת חפיפה: הראשי בעל `core/config.py`, `catalog_quality.py` ומדידה/דירוג חיפוש; סוכן האמינות בעל חלקי הטעינה והאינדקס ב-`search_service.py`; סוכן האבטחה בעל נתיבי search/products; סוכן הממשק בעל כל הממשק. סוכן האבטחה ערך גם את `resolve_role` ב-company_service בתיאום.

## מה בוצע ואומת

- נכתבה תכנית בת שישה שלבים, ונקראו הזיכרון הקיים, מבנה היישום, רכיבי שרת/ממשק ובדיקות.
- בתיקייה ובתיקיות האב לא נמצא מאגר Git פעיל. לא נוצר מאגר חדש ולא בוצעו commits. היסטוריית המקור עדיין לא אותרה.
- Python הקיים נבדק: 3.12.4, והייבוא של pytest, FastAPI, psycopg ו-Playwright הצליח.
- הנתיב שעבד: `C:\Users\arnonl\AppData\Local\Programs\Python\Python312\python.exe`. `py -3.12` דיווח שאין Python בסביבה המוגבלת. `rg.exe` שבקישור WinGet לא הופעל; נעשה שימוש בכלי PowerShell כחלופה.
- נמדדו כ-10 ג"ב פנויים בכונן C. state והקטלוגים כללו 324 קבצים, כ-192 מגהבייט, לפני הגיבוי.
- נוסף `scripts/backup_runtime.py`, ליצירת ZIP ובדיקת SHA-256 לכל קובץ. הגיבוי בוצע ואומת בהצלחה.
- הגיבוי: `runtime_backups/runtime-20260906T063508776636Z.zip`, גודל 154,500,468 בתים. מכיל state ו-out_catalogs, כולל מפתחות שנמצאים ב-state; לשמור מקומי. אינו כולל גיבוי PostgreSQL או `.env`.
- בדיקת שירות מקומי נכשלה; Docker לא היה זמין. נעשו ניסיונות הפעלה דרך Docker Desktop וה-CLI. לא התקבלה הוכחה שמנוע Docker עלה, ולא הופעלו שירותי הפרויקט. אין להסתמך על דיווח הזיכרון הישן ש-Docker פעיל.

## שינויים של הסוכן הראשי

- `backend/core/config.py`: ברירת מחדל לדרישת API key היא true; נוסף `ALLOW_LOCAL_BOOTSTRAP` כבוי כברירת מחדל; נוספה רשימת `CORS_ORIGINS` מוגדרת למקורות localhost של הממשק.
- `backend/services/company_service.py`: קובצי features/schedules מופנים ל-`settings.STATE_ROOT` במקום state יחסי.
- `backend/services/user_service.py`: תיקיית המשתמשים מופנית ל-STATE_ROOT, ונוסף ייבוא settings.
- `tests/conftest.py`: מגדיר נתיבי state/catalogs זמניים לפני ייבוא היישום; מסד בדיקה מופנה לפורט מקומי לא זמין, AI כבוי; כל בדיקה עוברת לתיקייה זמנית. זה בידוד בסיס שעדיין יש לבדוק מול כל חבילת הבדיקות. דרישת מפתח ציבורית כבויה רק בסביבת הבדיקה; הגנת ניהול החדשה עצמאית מכך.
- `.gitignore`: נוספו runtime_backups ו-artifacts.
- `backend/services/catalog_quality.py`: תוקנה צריכת iterable כפולה והטיפול בערכים שאינם dict; נוספו ספירת כפילויות/רשומות פסולות/חוסר בתמונות ובתיאורים, שורות JSON פגומות ונתוני זמן מהדו"ח; dedupe ללא company_id מפורש משתמש בחברה שברשומה; קריאת איכות משתמשת ב-active_company_dir החדש.
- לא שונו מנוע הסחיבה `pipeline/crawler/engine.py`, דירוג החיפוש, נתוני חברות, `.env` או Docker Compose בידי הראשי.

## סוכן האבטחה: נכתב, טרם נבדק

קבצים: `backend/core/security.py`, `backend/app.py`, `backend/routers/{companies,security,search,vendors}.py`, ותיקון ממוקד ב-`backend/services/company_service.py`.

- נוספו Principal, אימות מרכזי, בדיקת התאמה בין company_id למפתח, תלויות הרשאת ניהול וקטלוג, כללי רשת וקצב, ומסלול bootstrap מקומי מבוקר.
- ב-app חוברו תלויות הרשאה לנתיבי ניהול וחיפוש, עודכן CORS, והוחלפה חשיפה סטטית של קטלוגים בנתיבי קבצים מאומתים; הוגן גם מסך QA.
- עודכנו bootstrap/list/workspace, הגבלת טעינה ונתיבי ספקים לפי זהות מאומתת. resolve_role אינו אמור עוד לאפשר כל מפתח כשהרשימה המותרת ריקה.

**נותר קריטי:** WebSocket עדיין ללא אימות; סטטוס/לוגים/עצירה/השהיה של הסחיבה עדיין כלליים; יש לבדוק extra_args; products עדיין נשען על get_db ישן ואינו מבודד כראוי; נתיבי AI דורשים הפרדה בין הגדרות גלובליות לחברה. הורדת קבצי קטלוג עדיין צריכה לעבור ל-active_company_dir. הטעינה הידנית עדיין צריכה להתחבר לגרסה זמנית ולפרסום החדש. לא נוספו או הורצו בדיקות אבטחה.

המלצת הסוכן לבדיקות ניהול ותיקות: מפתח מפעיל מפורש ב-fixture ובכותרת x-super-admin-key. אין להזריק מפתח לכל TestClient באופן גורף, כדי שלא למסך בדיקות גישה אנונימית.

חוזה WebSocket שהוצע בלבד, וטרם מומש: הודעה ראשונה עם type=authenticate, company_id ושדה מפתח מתאים (super_admin_key / company_admin_key / api_key). בפורטל הקיים לא נמצא WebSocket פעיל; הלוגים נקראים דרך REST.

## סוכן האמינות: נכתב, טרם הושלם

קבצים: `backend/services/catalog_storage.py` חדש; שינויים ב-`crawler_service.py`, `search_service.py`, `automation_service.py`.

- storage: כתיבת JSON אטומית, גרסאות סחיבה תחת `_runs/{uuid}/companies/{cid}`, מצביע פעיל תחת `_active/{cid}.json`, וגילוי קבצים מפורסמים בלבד.
- crawler: סחיבה של חברה כותבת לתיקייה זמנית; נוספו `get_output_root(cid)` ו-`process_id()` והעברת תיקיית הבקרה ל-CLI.
- search: גילוי רק של הקטלוג הפעיל, מזהה מסמך שמופרד לפי חברה למניעת דריסה כששתי חברות חולקות URL, החלפת אינדקס זיכרון, איתור JSON פגום, ספירות טעינה בפועל וכשל כשמסד לא זמין; החלפת מוצרי חברה בתוך טרנזקציה עם rollback בכשל רשומה.
- automation: חיבור חלקי לשמירת תור ומזהי עבודות, רישום עבודות שנקטעו, שמירת תחילת הרצה, שמירת PID ומדידת איכות מהגרסה הזמנית.

**פערים קריטיים להמשך, לפי הסוכן:**

1. `_ingest_company()` עדיין קורא מ-settings.OUT_ROOT, ולכן מסלול סחיבה חדש עלול לטעון את הקטלוג הפעיל הקודם. פונקציית פרסום הגרסה טרם חוברה.
2. `ingest_now(cid, out_root=...)` תוכנן ותואם עם סוכן האבטחה, אך **לא מומש**.
3. סיום עם exit_code=None עדיין עלול להיחשב הצלחה; צריך לעצור פרסום בכשל תהליך או איכות נמוכה ולשמור על המצב התקין הקודם.
4. סחיבות תיקון AI צריכות ללכוד staging root/PID חדשים ולשמר מקורות שלא נסחבו מחדש.
5. נותר לשמור את מצב התור בכל מסלולי סיום, אימוץ עבודה, retry ותחילת העבודה הבאה; לא לחדש job_id בדרך. יש לחסום הרצות בזמן שתהליך ישן שנותק עוד חי.
6. שדות הממשק המתוכננים phase/error/collected_products/searchable_products/last_collected_at/active_catalog_version/catalog_available עדיין לא נוספו.
7. אטומיות משולבת בין commit למסד לבין החלפת מצביע הקבצים דורשת השלמה ותרחישי התאוששות.

ממשקים מוסכמים שכבר קיימים: `active_company_dir(out_root,cid)`, `active_manifest(out_root,cid)`, `catalog_files(out_root,company_id=None)` בתוך catalog_storage. מדידת איכות מחוברת אליהם. נתיבי קבצים וחיפוש חי עדיין דורשים אינטגרציה. לא הורצו בדיקות או טעינת נתוני אמת.

## סוכן הממשק: נכתב, טרם נבנה

קבצים: `scripts/admin-portal/src/{api.ts,App.tsx,types.ts,components/CompanyIndexes.tsx,components/TopBar.tsx}`.

שינויי API וכותרות אימות, התאמות במצב המפתחות/כניסה ובמסך האינדקסים החלו. נותרו נקודות ביניים ידועות:

ב-App הוסרה הנפקת מפתחות אוטומטית בכניסה והוסר fallback למפתח חברה לא מזוהה; נוספה כניסת מנהל חברה עם מזהה ומפתח. ב-TopBar נוסף טופס כניסה עם מצב שגיאה וטעינת מפתחות לבעל הרשאה קיימת. api.ts מוסיף כותרת חברה לנתיבי ניהול ומפתחות ל-bootstrap, לכיול ולשמירת recipe. types.ts כולל את שדות מצב האוטומציה המתוכננים. זרימת הכניסה דורשת השלמה ובדיקה, וגם פונקציות AI ישנות נוספות צריכות לקבל מפתחות.

- `api.preCrawlProbeSite` ו-`applySiteRecipe` דורשות כעת `(keys,data)`. CompanyIndexes עודכן, אך הקריאות הישנות ב-SmartAiCrawler.tsx עדיין מעבירות ארגומנט אחד. זה צפוי לשבור בנייה עד להשלמה.
- נוספו מחלקות CSS בשם indexes-grid, company-login ו-status-error, אך הסגנונות עדיין לא נוספו.
- פאנל מצבי האוטומציה, בדיקות דפדפן, CI, build ו-dist עדיין לא הושלמו.
- בדיקת lint בסיסית לפני השינויים דיווחה 57 שגיאות ו-4 אזהרות, בעיקר any, משתנים לא בשימוש וייצוא i18n. לא נטען שהן כולן חדשות.
- התקנת @playwright/test נכשלה בגלל EPERM בכתיבה ל-npm-cache מחוץ לסביבת העבודה. package.json לא שונה. בהמשך להשתמש ב-cache בתוך workspace.

## בדיקות ותהליכים בעת ההפסקה

- הראשי התחיל `python -m pytest --no-cov -q` לאחר הוספת הבידוד. הריצה הופסקה לבקשת המשתמש, פלטה מספר בדיקות עוברות ולפחות F אחד. אין דו"ח כשל מלא או תוצאת חבילה, ואין מדידת כיסוי מעודכנת.
- הופסק גם ניסיון `docker desktop start` שהיה עדיין תלוי. אין להשאיר את ניסיונות ההרצה הישנים כמשימות להמתנה.
- הסוכנים לא השאירו בדיקות או תהליכי פיתוח שהם הפעילו. לא הורץ שרת פיתוח חדש, לא נבנו תמונות Docker ולא בוצעה פריסה.
- כל השינויים נמצאים בקבצים המשותפים. אין לבצע reset, מחיקה או שחזור גורף כדי לחזור למצב קודם.

## סדר חזרה מומלץ

1. לקרוא מסמך זה ואת התכנית; לבדוק את הקוד בפועל ולחדש את חלוקת הסוכנים, ללא חזרה על הגיבוי והסקירה שכבר בוצעו.
2. להשלים קודם את חיבור staging → איכות → טרנזקציה → פרסום ואת פערי ההרשאות. לתקן את קריאות API החסרות בממשק.
3. להריץ בדיקות ממוקדות בסביבה מבודדת ולטפל בכשל הבסיס; לאחר מכן להריץ חבילה מלאה ובניית ממשק. אין להפעיל אוטומציה מול נתוני אמת כשהמסלול חלקי.
4. להשלים תור והתאוששות, מדדים וחיווי בממשק, מטריצת הרשאות ובדיקות כשל/בידוד.
5. להשלים תכנית איכות לפי מקור, מאגר שאילתות בעברית/אנגלית, בדיקות חיפוש ו-MCP מקצה לקצה; חיבור חי ל-Glassix מותנה בזמינותו. Dirxion נשאר שלב מאוחר.
6. לברר זמינות Docker, להשלים גיבוי PostgreSQL, בדיקת שחזור והפעלה. לאחר שינוי ממשק לבנות dist ושתי תמונות Docker לפי הזיכרון הוותיק.
7. להשלים CI ובדיקת דפדפן למסלול חברה → אינדקס → סחיבה → חיפוש, ולעדכן מסמכי הפעלה ותוצאות מאומתות.

ממצא מקור שכבר נבדק: דו"ח Brady של גמידה מציג 49 עמודים, כ-930 שניות ו-0 מוצרים. דו"ח MasterLock באותו נתיב לא נמצא. טרם תוקנו המקורות ולא הורץ פיילוט סחיבה חדש.
