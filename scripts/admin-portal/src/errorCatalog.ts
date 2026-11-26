// What a person reads when the server refuses or fails, by the code the server gives the
// error (backend/core/errors.py). tests/test_error_envelope.py checks that every code the
// server can send is here. The English text is the server's own sentence.

export const HEBREW_ERRORS: Record<string, string> = {
    // A kind of failure, for an error with no sentence of its own
    bad_request: 'הבקשה אינה תקינה',
    unauthorized: 'נדרשת כניסה לחשבון',
    forbidden: 'אין הרשאה לבצע את הפעולה',
    not_found: 'מה שחיפשתם לא נמצא',
    conflict: 'הפעולה מתנגשת עם מצב קיים',
    too_large: 'הקובץ או הבקשה גדולים מדי',
    invalid_request: 'הנתונים שנשלחו אינם תקינים',
    rate_limited: 'יותר מדי בקשות. נסו שוב בעוד רגע',
    upstream_failed: 'שירות חיצוני לא ענה כראוי',
    unavailable: 'השירות אינו זמין כרגע. נסו שוב בעוד רגע',
    server_error: 'אירעה שגיאה בשרת. נסו שוב, ואם היא חוזרת פנו למפעיל',
    network: 'אין חיבור לשרת. בדקו שהשירות פועל ונסו שוב',

    // A sentence the server says word for word
    invalid_company_id: 'מזהה החברה אינו תקין',
    company_required: 'לא נבחרה חברה',
    company_not_found: 'החברה לא נמצאה',
    company_inactive: 'החברה כבויה',
    open_company_first: 'פתחו חברה כדי לבצע את הפעולה',
    scope_mismatch_session: 'המשתמש שנכנס שייך לחברה אחרת',
    scope_mismatch_credentials: 'המפתח שהוזן שייך לחברה אחרת',
    scope_conflict: 'נשלחו כמה חברות בבקשה אחת',
    credentials_required: 'נדרשים פרטי כניסה תקינים',
    admin_required: 'הפעולה דורשת מנהל',
    operator_required: 'הפעולה דורשת מפתח מפעיל',
    operator_only_create: 'רק המפעיל יכול ליצור חברות',
    operator_only_delete: 'רק המפעיל יכול למחוק חברות',
    ip_not_allowed: 'הכתובת שממנה נשלחה הבקשה אינה מורשית',
    keys_hidden_from_users: 'משתמש שנכנס עם שם וסיסמה אינו יכול לראות מפתחות',
    source_not_allowed: 'ההרשאה שלכם אינה כוללת את המקור הזה',
    role_not_allowed: 'התפקיד שלכם אינו מאפשר את הפעולה',
    session_expired: 'תוקף הכניסה פג. היכנסו שוב',
    cross_site_blocked: 'כניסה מאתר אחר אינה מותרת',
    session_verification: 'נדרש אימות מחדש. רעננו את הדף ונסו שוב',
    catalog_file_not_found: 'קובץ הקטלוג לא נמצא',
    no_collectable_content: 'לא נאסף תוכן תקין להעברה לחיפוש',
    source_browser_unavailable: 'שירות הדפדפן המקומי אינו פועל. הפעילו את קיצור הדרך של Indexify.',
    source_browser_cooldown: 'הניסיונות למקור מושהים. זמן ההמתנה שנותר מופיע בכרטיס החיבור.',
    source_browser_forbidden: 'הגישה לדפדפן המקור אינה זמינה בחברה זו',
    source_browser_not_found: 'מקור הידע לא נמצא',
    source_browser_command_not_found: 'פעולת הדפדפן אינה זמינה',
    page_not_found: 'העמוד לא נמצא',
    product_not_found: 'המוצר לא נמצא',
    user_not_found: 'המשתמש לא נמצא',
    index_fields_required: 'חסרים שם האינדקס וכתובת ההתחלה',
    index_missing: 'האינדקס שכויל לא נמצא, ולכן אי אפשר לצרף אליו את ההערה',
    choose_source: 'בחרו לפחות מקור אחד',
    question_required: 'כתבו שאלה',
    invalid_url: 'הכתובת אינה תקינה. היא צריכה להתחיל ב-http:// או ב-https://',
    vector_unavailable: 'חיפוש הוקטורים אינו זמין כרגע',
};

// These say only what kind of failure it was. When the server adds a sentence of its own
// (a reason it built at run time), it follows in brackets, so the reason is not lost.
export const KIND_ONLY = new Set([
    'bad_request', 'unauthorized', 'forbidden', 'not_found', 'conflict', 'too_large',
    'invalid_request', 'rate_limited', 'upstream_failed', 'unavailable', 'server_error',
]);
