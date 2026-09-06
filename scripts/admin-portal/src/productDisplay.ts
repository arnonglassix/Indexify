export function asText(value: unknown): string {
    if (value == null) return '';
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
        return String(value).trim();
    }
    return '';
}

function isPlausibleCatalogNumber(value: string): boolean {
    const text = value.trim();
    if (!text) return false;
    const low = text.toLowerCase();
    if (['custom', 'false', 'true', 'n/a', 'na', 'none', 'null', 'undefined'].includes(low)) return false;
    if (/^\d{11,}$/.test(text.replace(/[\s-]/g, ''))) return false;
    if (/^[a-z]{2,10}\d{2}flx$/i.test(text)) return false;
    return true;
}

function pickCatalogNumber(row: Record<string, unknown>): string {
    for (const key of ['catalog_number', 'sku', 'mpn']) {
        const value = asText(row[key]);
        if (isPlausibleCatalogNumber(value)) return value;
    }
    return '';
}

function pushUrl(out: string[], value: unknown) {
    const raw = asText(value);
    if (!raw) return;
    const looksLikeUrl = /^https?:\/\//i.test(raw) || raw.startsWith('//') || raw.startsWith('data:image');
    if (!looksLikeUrl) return;
    const url = raw.startsWith('//') ? `https:${raw}` : raw;
    if (!out.includes(url)) out.push(url);
}

export function pickImageUrls(data: Record<string, unknown>): string[] {
    const urls: string[] = [];
    pushUrl(urls, data.image_url);
    if (Array.isArray(data.image_urls)) {
        for (const item of data.image_urls) pushUrl(urls, item);
    }
    pushUrl(urls, data.og_image);
    const og = data.og;
    if (og && typeof og === 'object') {
        const rec = og as Record<string, unknown>;
        pushUrl(urls, rec['og:image']);
        pushUrl(urls, rec['og:image:url']);
    }
    pushUrl(urls, data.thumbnail);
    pushUrl(urls, data.thumbnail_url);
    return urls;
}

function joinList(value: unknown, limit = 8): string {
    if (Array.isArray(value)) {
        return value.map((item) => asText(item)).filter(Boolean).slice(0, limit).join(' · ');
    }
    return asText(value);
}

export interface ProductRowFields {
    productName: string;
    brand: string;
    model: string;
    catalogNumber: string;
    sku: string;
    mpn: string;
    gtin: string;
    bookCode: string;
    price: string;
    currency: string;
    availability: string;
    description: string;
    features: string;
    specs: string;
    breadcrumbs: string;
    url: string;
    images: string[];
    imageUrl: string;
}

export function extractProductFields(data: Record<string, unknown> | undefined | null): ProductRowFields {
    const row = data || {};
    const images = pickImageUrls(row);
    const price = asText(row.price);
    const currency = asText(row.price_currency);
    const crumbs = Array.isArray(row.breadcrumbs) ? row.breadcrumbs.map((item) => asText(item)).filter(Boolean).join(' › ') : asText(row.breadcrumbs);
    return {
        productName: asText(row.product_name || row.title || row.h1 || row.name),
        brand: asText(row.brand),
        model: asText(row.model),
        catalogNumber: pickCatalogNumber(row),
        sku: asText(row.sku),
        mpn: asText(row.mpn),
        gtin: asText(row.gtin),
        bookCode: asText(row.book_code),
        price,
        currency,
        availability: asText(row.availability),
        description: asText(row.product_description || row.description || row.meta_description || row.description_snippet),
        features: joinList(row.key_features || row.features),
        specs: asText(row.specifications_text || row.specifications),
        breadcrumbs: crumbs,
        url: asText(row.url),
        images,
        imageUrl: images[0] || '',
    };
}

export function formatPrice(price: string, currency: string): string {
    if (!price && !currency) return '';
    return [price, currency].filter(Boolean).join(' ');
}
