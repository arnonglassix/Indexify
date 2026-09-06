# הפעלה, גיבוי ושחזור — HOLYCOW INDEX

מסמך תפעולי. עודכן: 2026-09-06.

## הפעלה

### Docker (מומלץ)

```bash
docker compose up -d --build
```

- שרת + פורטל + MCP: `http://127.0.0.1:8777/portal/` ו-`http://127.0.0.1:8777/mcp`
- פורטל פיתוח (proxy ל-API): `http://127.0.0.1:3000`
- בריאות: `http://127.0.0.1:8777/health` — `pgvector_connected` אמור להיות `true`.

סחיבה חד-פעמית ידנית:

```bash
docker compose --profile crawl run --rm pipeline --mode crawl-sync --out /app/out_catalogs
```

### הרצה מקומית (ללא Docker)

הבקאנד דורש PostgreSQL עם pgvector דרך `DATABASE_URL`. ללא מסד זמין החיפוש נופל אוטומטית לאינדקס-בזיכרון, וטעינה למסד תדווח `PostgreSQL is unavailable; previous searchable catalog was preserved` — הקטלוג הפעיל הקודם נשמר.

## מודל גרסאות הקטלוג

כל סחיבה כותבת לתיקיית גרסה זמנית תחת `out_catalogs/_runs/{uuid}/companies/{cid}`. רק לאחר שהטעינה למסד הצליחה מקודם מצביע פעיל אטומי (`out_catalogs/_active/{cid}.json`) לגרסה החדשה. לכן:

- כשל תהליך (exit code שאינו 0 או לא ידוע), רשומה פגומה, או מסד לא זמין — לא מפרסמים; הגרסה התקינה האחרונה נשארת זמינה לחיפוש.
- בממשק החברה מוצגת הבחנה בין **נאספו** (`collected_products`, מה שנסחב בריצה האחרונה) לבין **זמינים לחיפוש** (`searchable_products`, הגרסה שפורסמה), לצד `active_catalog_version`.
- טעינה ידנית (`/v1/admin/companies/{cid}/ingest`) גם היא נכנסת לגרסה זמנית ומפורסמת אטומית; אינדקסים קיימים נשמרים.

## גיבוי

הסקריפט `scripts/backup_runtime.py` יוצר ZIP של `state/` ו-`out_catalogs/` עם SHA-256 לכל קובץ, ומאמת אותו מיד.

```bash
python scripts/backup_runtime.py --destination runtime_backups
```

אימות גיבוי קיים:

```bash
python scripts/backup_runtime.py --verify runtime_backups/runtime-YYYYMMDD...Z.zip
```

**לפני גיבוי** יש לעצור כותבים (אוטומציה/סחיבה) לצילום עקבי. הגיבוי **אינו** כולל את PostgreSQL או את `.env`.

### גיבוי PostgreSQL (נפרד)

```bash
pg_dump "$DATABASE_URL" -Fc -f runtime_backups/pg-$(date -u +%Y%m%dT%H%M%SZ).dump
```

## שחזור

1. עצור את השירות/הסחיבה.
2. חלץ את ה-ZIP לשורש הפרויקט (משחזר `state/` ו-`out_catalogs/` כולל מצביעי `_active`):
   ```bash
   python -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" runtime_backups/runtime-....zip .
   ```
3. שחזר את המסד:
   ```bash
   pg_restore --clean --if-exists -d "$DATABASE_URL" runtime_backups/pg-....dump
   ```
4. הפעל מחדש ובדוק `/health`. אם המסד ריק אך קבצי הקטלוג קיימים, טעינה מחדש מתבצעת דרך `bootstrap_existing_catalogs` באתחול, או ידנית לכל חברה.

## בדיקות

```bash
python -m pytest
```

הבדיקות מבודדות את אחסון-הריצה לתיקייה זמנית (ראה `tests/conftest.py`) ואינן דורשות מסד — מסלול המסד מדלג בחן כשאין חיבור.

בסביבת Windows, אם ספריית ה-temp הדיפולטית של pytest נעולה בהרשאות, יש לכוון `--basetemp` לתיקייה נקייה:

```bash
python -m pytest --basetemp=<תיקייה-נקייה>
```

סף כיסוי מוגדר: 60% (נמדד ~61%). CI מריץ את בדיקות ה-Python וגם typecheck+build של פורטל הניהול.
