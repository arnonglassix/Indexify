import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Icon } from './icons';

interface Props {
    children: ReactNode;
}

interface State {
    hasError: boolean;
    error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
    public state: State = {
        hasError: false,
        error: null,
    };

    public static getDerivedStateFromError(error: Error): State {
        return { hasError: true, error };
    }

    public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
        console.error('Uncaught error in admin portal:', error, errorInfo);
    }

    public render() {
        if (this.state.hasError) {
            return (
                <div
                    style={{
                        padding: '40px 20px',
                        textAlign: 'center',
                        maxWidth: '600px',
                        margin: '60px auto',
                        background: '#ffffff',
                        borderRadius: '16px',
                        border: '1.5px solid #fecaca',
                        boxShadow: '0 4px 20px rgba(239, 68, 68, 0.08)',
                        fontFamily: 'system-ui, sans-serif',
                        direction: 'rtl',
                    }}
                >
                    <div style={{ fontSize: '40px', marginBottom: '14px' }}></div>
                    <h2 style={{ color: '#991b1b', margin: '0 0 10px 0', fontSize: '20px', fontWeight: 800 }}>
                        התרחשה שגיאה בעת טעינת המסך
                    </h2>
                    <p style={{ color: '#475569', fontSize: '14px', lineHeight: '1.6', margin: '0 0 20px 0' }}>
                        המערכת נתקלה בבעיה רגעית. תוכל לרענן את העמוד או לאפס את המטמון.
                    </p>
                    {this.state.error && (
                        <pre
                            style={{
                                background: '#fef2f2',
                                color: '#b91c1c',
                                padding: '12px',
                                borderRadius: '8px',
                                fontSize: '12px',
                                textAlign: 'left',
                                direction: 'ltr',
                                overflowX: 'auto',
                                marginBottom: '20px',
                            }}
                        >
                            {this.state.error.message}
                        </pre>
                    )}
                    <button
                        onClick={() => window.location.reload()}
                        style={{
                            background: '#4f46e5',
                            color: '#ffffff',
                            border: 'none',
                            padding: '10px 24px',
                            borderRadius: '10px',
                            fontSize: '14px',
                            fontWeight: 700,
                            cursor: 'pointer',
                        }}
                    >
                        <Icon name="refresh" size={14} /> רענן עמוד מחדש
                    </button>
                </div>
            );
        }

        return this.props.children;
    }
}
