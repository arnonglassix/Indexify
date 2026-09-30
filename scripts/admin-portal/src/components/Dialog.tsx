import { useEffect, useId, useRef, type ReactNode } from 'react';
import { useI18n } from '../i18n';
import { Icon } from './icons';

// Elements the keyboard can reach. A tabindex of -1 is reachable by script only.
const FOCUSABLE = 'a[href], button:not([disabled]), textarea:not([disabled]), select:not([disabled]), input:not([disabled]):not([type="hidden"]), [tabindex]:not([tabindex="-1"])';

/** The controls in `root` the keyboard can reach now: not hidden, not display:none. */
function reachable(root: HTMLElement | null): HTMLElement[] {
    return Array.from(root?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? [])
        .filter(element => element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden');
}

// How many dialogs are open, so the page behind stops scrolling with the first and scrolls again after the last.
let open = 0;
let pageOverflow = '';

function lockPage() {
    if (open++ === 0) { pageOverflow = document.body.style.overflow; document.body.style.overflow = 'hidden'; }
}
function unlockPage() {
    if (--open === 0) document.body.style.overflow = pageOverflow;
}

interface DialogProps {
    /** The heading; it also names the dialog for a screen reader. */
    title: ReactNode;
    onClose: () => void;
    wide?: boolean;
    /** The widest the dialog may be, for one that needs less than the standard width. */
    maxWidth?: number | string;
    /** Whether Escape and a click on the backdrop close it. A form with unsaved work keeps this off;
     *  its close button still works. */
    closeOnOutside?: boolean;
    /** Disables the close button while the dialog is busy and must not be left. */
    closeDisabled?: boolean;
    children: ReactNode;
}

/**
 * The one dialog of the portal. It puts the keyboard in the dialog when it opens, keeps Tab
 * inside it, closes it on Escape, gives the focus back to what had it, and stops the page
 * behind from scrolling.
 */
export function Dialog({ title, onClose, wide = false, maxWidth, closeOnOutside = true, closeDisabled = false, children }: DialogProps) {
    const { lang } = useI18n();
    const headingId = useId();
    const box = useRef<HTMLDivElement>(null);
    // Read while rendering, before a field inside asks for the focus, so it is the opener that gets it back.
    const opener = useRef(document.activeElement instanceof HTMLElement ? document.activeElement : null);

    useEffect(() => {
        const before = opener.current;
        lockPage();
        const dialog = box.current;
        // A field that took the focus itself (autoFocus) keeps it; else the first control that is not the close button.
        if (dialog && (!dialog.contains(document.activeElement) || document.activeElement === dialog)) {
            (reachable(dialog).find(element => !element.classList.contains('modal-close')) ?? dialog).focus();
        }
        return () => {
            unlockPage();
            if (before && document.contains(before)) before.focus();
        };
    }, []);

    function keep(event: React.KeyboardEvent<HTMLDivElement>) {
        if (event.defaultPrevented) return;
        if (event.key === 'Escape' && closeOnOutside && !closeDisabled) {
            event.stopPropagation();
            onClose();
            return;
        }
        if (event.key !== 'Tab') return;
        const inside = reachable(box.current);
        if (inside.length === 0) { event.preventDefault(); return; }
        const first = inside[0], last = inside[inside.length - 1];
        const active = document.activeElement;
        if (event.shiftKey && (active === first || active === box.current)) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && active === last) { event.preventDefault(); first.focus(); }
    }

    return (
        <div className="modal-overlay" onMouseDown={event => { if (event.target === event.currentTarget && closeOnOutside && !closeDisabled) onClose(); }}>
            <div ref={box} className={wide ? 'modal modal-wide' : 'modal'} role="dialog" aria-modal="true" aria-labelledby={headingId}
                tabIndex={-1} style={maxWidth === undefined ? undefined : { maxWidth }} onKeyDown={keep}>
                <div className="modal-header">
                    <h2 id={headingId}>{title}</h2>
                    <button type="button" className="modal-close" onClick={onClose} disabled={closeDisabled}
                        aria-label={lang === 'he' ? 'סגירה' : 'Close'}><Icon name="close" size={15} /></button>
                </div>
                {children}
            </div>
        </div>
    );
}
