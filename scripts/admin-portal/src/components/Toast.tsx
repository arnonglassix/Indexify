import { useEffect } from 'react';
import { Icon } from './icons';

interface ToastProps {
    message: string;
    type: 'info' | 'success' | 'error';
    onClose: () => void;
}

const iconName: Record<string, string> = { info: 'info', success: 'check', error: 'warning' };

export function Toast({ message, type, onClose }: ToastProps) {
    useEffect(() => {
        const t = setTimeout(onClose, 4000);
        return () => clearTimeout(t);
    }, [message, onClose]);

    return (
        <div className={`toast toast-${type}`} onClick={onClose}>
            <span className="toast-icon"><Icon name={iconName[type]} size={16} /></span>
            <span className="toast-msg">{message}</span>
            <button className="toast-close"><Icon name="close" size={14} /></button>
        </div>
    );
}
