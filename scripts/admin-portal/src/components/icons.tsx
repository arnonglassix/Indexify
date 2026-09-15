import type { ReactElement, ReactNode } from 'react';

// Shared professional icon set — monochrome, stroke-based, inherits currentColor.
// Use <Icon name="..." /> everywhere instead of emoji.

function S({ children, size = 18 }: { children: ReactNode; size?: number }): ReactElement {
    return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
             strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
             style={{ display: 'block' }}>{children}</svg>
    );
}

const PATHS: Record<string, ReactNode> = {
    // navigation
    overview: <><rect x="3" y="3" width="7" height="9" rx="1.2" /><rect x="14" y="3" width="7" height="5" rx="1.2" /><rect x="14" y="12" width="7" height="9" rx="1.2" /><rect x="3" y="16" width="7" height="5" rx="1.2" /></>,
    indexes: <><path d="M12 2 2 7l10 5 10-5-10-5Z" /><path d="m2 17 10 5 10-5" /><path d="m2 12 10 5 10-5" /></>,
    crawl: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18" /><path d="M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z" /></>,
    globe: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18" /><path d="M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z" /></>,
    search: <><circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" /></>,
    robot: <><rect x="3" y="4" width="18" height="13" rx="3" /><path d="m8 20 4-3 4 3" /><circle cx="9.2" cy="10.5" r="1" /><circle cx="14.8" cy="10.5" r="1" /></>,
    team: <><circle cx="9" cy="8" r="3.2" /><path d="M3 20a6 6 0 0 1 12 0" /><path d="M16 5.6a3 3 0 0 1 0 5.4" /><path d="M18 20a6 6 0 0 0-3.2-5.3" /></>,
    home: <><path d="m3 11 9-8 9 8" /><path d="M5 10v10h14V10" /></>,
    building: <><rect x="4" y="3" width="16" height="18" rx="1.5" /><path d="M9 8h.01M15 8h.01M9 12h.01M15 12h.01M9 16h6" /></>,
    security: <><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6l-8-3Z" /></>,
    shield: <><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6l-8-3Z" /></>,
    lock: <><rect x="4.5" y="10" width="15" height="10" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3" /></>,
    back: <><path d="m14 6-6 6 6 6" /></>,
    // domains
    stethoscope: <><path d="M6 3v6a4 4 0 0 0 8 0V3" /><path d="M6 3H4M14 3h2" /><path d="M10 13v2a5 5 0 0 0 10 0v-1" /><circle cx="20" cy="12" r="2" /></>,
    car: <><path d="M5 13l1.5-4.5A2 2 0 0 1 8.4 7h7.2a2 2 0 0 1 1.9 1.5L19 13" /><path d="M4 13h16v5H4z" /><circle cx="7.5" cy="18" r="1.4" /><circle cx="16.5" cy="18" r="1.4" /></>,
    vest: <><path d="M8 3l4 3 4-3v18H8z" /><path d="M12 6v15" /><path d="M8 3 4 6v9h4M16 3l4 3v9h-4" /></>,
    cart: <><circle cx="9" cy="20" r="1.4" /><circle cx="17" cy="20" r="1.4" /><path d="M2 3h2l2.4 12h11L20 7H6" /></>,
    package: <><path d="M12 2 3 7v10l9 5 9-5V7l-9-5Z" /><path d="m3 7 9 5 9-5M12 12v10" /></>,
    wand: <><path d="M4 20 17 7" /><path d="M15 5l2 2" /><path d="M19 3v3M22 5h-3M6 10l1 2 2 1-2 1-1 2-1-2-2-1 2-1z" /></>,
    sliders: <><path d="M4 21v-6M4 11V3M12 21v-8M12 9V3M20 21v-4M20 13V3" /><circle cx="4" cy="13" r="2" /><circle cx="12" cy="7" r="2" /><circle cx="20" cy="15" r="2" /></>,
    clipboard: <><rect x="6" y="4" width="12" height="17" rx="2" /><rect x="9" y="2.5" width="6" height="3.5" rx="1" /><path d="M9 11h6M9 15h6" /></>,
    spider: <><circle cx="12" cy="12" r="3" /><path d="M9 11 4 8M9 13l-5 3M15 11l5-3M15 13l5 3M10.5 9.4 8 5M13.5 9.4 16 5M10.5 14.6 8 19M13.5 14.6 16 19" /></>,
    brain: <><path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-1 5 3 3 0 0 0 2 4 3 3 0 0 0 5 1V4.5A3 3 0 0 0 9 4Z" /><path d="M15 4a3 3 0 0 1 3 3 3 3 0 0 1 1 5 3 3 0 0 1-2 4 3 3 0 0 1-5 1" /></>,
    tools: <><path d="M14.5 5.5a3.5 3.5 0 0 1 4.6 4.6L8 21l-4-4 11.1-11.1a3.5 3.5 0 0 1 -.6.6Z" /><path d="m14 7 3 3" /></>,
    // roles / status
    crown: <><path d="M4 8l3.5 3L12 5l4.5 6L20 8l-1.5 10H5.5L4 8Z" /></>,
    edit: <><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4 12.5-12.5Z" /></>,
    eye: <><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" /></>,
    close: <><path d="M6 6l12 12M18 6 6 18" /></>,
    trash: <><path d="M4 7h16" /><path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2" /><path d="M6 7l1 13a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-13" /><path d="M10 11v6M14 11v6" /></>,
    refresh: <><path d="M21 12a9 9 0 1 1-2.6-6.4" /><path d="M21 4v5h-5" /></>,
    plus: <><path d="M12 5v14M5 12h14" /></>,
    link: <><path d="M9 15 15 9" /><path d="M10 6.5 12 4.5a4 4 0 0 1 6 6l-2 2" /><path d="M14 17.5 12 19.5a4 4 0 0 1-6-6l2-2" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-2.7 1.1V21a2 2 0 1 1-4 0v-.1A1.6 1.6 0 0 0 7 19.4a1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.6 1.6 0 0 0 3.6 14H3.5a2 2 0 1 1 0-4h.1A1.6 1.6 0 0 0 5 7.6l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.6 1.6 0 0 0 10 3.6V3.5a2 2 0 1 1 4 0v.1A1.6 1.6 0 0 0 17 5l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0 .3 1.8h.1a2 2 0 1 1 0 4h-.1Z" /></>,
    check: <><path d="M5 13l4 4L19 7" /></>,
    warning: <><path d="M12 3 2 20h20L12 3Z" /><path d="M12 10v5M12 18h.01" /></>,
    download: <><path d="M12 3v12" /><path d="m7 11 5 5 5-5" /><path d="M4 20h16" /></>,
    upload: <><path d="M12 16V4" /><path d="m7 9 5-5 5 5" /><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4" /></>,
    file: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" /><path d="M14 3v5h5" /></>,
    rocket: <><path d="M5 15c-1.5 1.5-2 5-2 5s3.5-.5 5-2" /><path d="M9 11a12 12 0 0 1 8-7c1 3-.5 6-2 8l-4 4-4-4Z" /><circle cx="14.5" cy="9.5" r="1.2" /></>,
    key: <><circle cx="8" cy="15" r="4" /><path d="m11 12 8-8" /><path d="m17 5 2 2M15 7l2 2" /></>,
    chart: <><path d="M4 20V10M10 20V4M16 20v-7M20 20H3" /></>,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    calendar: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M3 9h18M8 3v4M16 3v4" /></>,
    chat: <><path d="M21 12a8 8 0 0 1-11.5 7.2L3 21l1.8-6.5A8 8 0 1 1 21 12Z" /></>,
    sparkles: <><path d="M12 4l1.6 4.4L18 10l-4.4 1.6L12 16l-1.6-4.4L6 10l4.4-1.6L12 4Z" /><path d="M19 15l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z" /></>,
    theater: <><path d="M4 6h7v5a3.5 3.5 0 0 1-7 0V6Z" /><path d="M13 9h7v5a3.5 3.5 0 0 1-7 0V9Z" /><path d="M6 8.5h.01M9 8.5h.01M15 11.5h.01M18 11.5h.01" /></>,
    external: <><path d="M7 17 17 7" /><path d="M9 7h8v8" /></>,
    expand: <><path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3" /></>,
    info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></>,
};

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 18, className }: { name: string; size?: number; className?: string }): ReactElement | null {
    const p = PATHS[name];
    if (!p) return null;
    return <span className={`hc-ico${className ? ' ' + className : ''}`}><S size={size}>{p}</S></span>;
}
