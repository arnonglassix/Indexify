import type { Company } from '../types';
import { Icon } from './icons';
import { useI18n } from '../i18n';

interface CompanyDashboardProps {
    company: Company;
}

export function CompanyDashboard({ company }: CompanyDashboardProps) {
    const { lang, dir } = useI18n();
    const src = company.dashboard_url || `/qa/company/${encodeURIComponent(company.company_id)}`;

    const openFullscreen = async () => {
        const f = document.getElementById('companyFrame') as HTMLIFrameElement;
        if (f?.requestFullscreen) {
            try {
                await f.requestFullscreen();
            } catch {
                /* noop */
            }
        }
    };

    return (
        <div style={{ direction: dir }}>
            <div className="section-title">
                 {lang === 'he' ? `לוח מדדים ודשבורד: ${company.name}` : `Company Dashboard: ${company.name}`}
            </div>
            <div className="dashboard-toolbar">
                <span className="chip">
                    {company.name} ({company.company_id})
                </span>
                <div className="inline" style={{ gap: '8px' }}>
                    <button
                        className="btn ghost"
                        onClick={() => window.open(src, '_blank', 'noopener,noreferrer')}
                    >
                        {lang === 'he' ? 'פתח בכרטיסייה נפרדת' : 'Open in Tab'} <Icon name="external" size={14} />
                    </button>
                    <button className="btn ghost" onClick={openFullscreen}>
                        {lang === 'he' ? 'מסך מלא' : 'Full Screen'} <Icon name="expand" size={14} />
                    </button>
                </div>
            </div>
            <iframe id="companyFrame" className="iframe" src={src} title="Company Dashboard" />
        </div>
    );
}
