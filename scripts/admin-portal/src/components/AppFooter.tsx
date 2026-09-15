/** Credit line at the bottom of every screen of the portal. */
export function AppFooter() {
    const year = new Date().getFullYear();
    return (
        <footer className="app-footer">
            {/* English in a right-to-left page: kept left-to-right so it reads in order. */}
            <bdi dir="ltr">
                © {year} · Concept, Architecture &amp; Construction by{' '}
                <a href="https://holycow.co.il" target="_blank" rel="noopener noreferrer">HolyCow.co.il</a>
            </bdi>
        </footer>
    );
}
