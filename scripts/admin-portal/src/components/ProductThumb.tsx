import { useState } from 'react';

interface ProductThumbProps {
    urls: string[];
    alt: string;
    size?: number;
}

export function ProductThumb({ urls, alt, size = 52 }: ProductThumbProps) {
    const [failed, setFailed] = useState<Record<string, boolean>>({});
    const visible = urls.filter((url) => url && !failed[url]).slice(0, 3);
    const extra = Math.max(0, urls.length - visible.length);

    if (visible.length === 0) {
        return (
            <div
                className="thumb-placeholder"
                style={{ width: size, height: size }}
                title={alt || 'No image'}
            >
                —
            </div>
        );
    }

    return (
        <div className="thumb-stack">
            {visible.map((url, index) => (
                <a key={`${url}-${index}`} href={url} target="_blank" rel="noopener noreferrer" title={alt}>
                    <img
                        className="thumb-img"
                        src={url}
                        alt={alt || 'product'}
                        width={size}
                        height={size}
                        referrerPolicy="no-referrer"
                        loading="lazy"
                        onError={() => setFailed((prev) => ({ ...prev, [url]: true }))}
                    />
                </a>
            ))}
            {extra > 0 && <span className="thumb-more">+{extra}</span>}
        </div>
    );
}
