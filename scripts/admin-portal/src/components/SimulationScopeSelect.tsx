export interface SimulationScope {
    key: string;
    label: string;
    sources: string[];
}

interface Props {
    scopes: SimulationScope[];
    selected: string;
    onChange: (key: string) => void;
    he: boolean;
    disabled?: boolean;
}

export function SimulationScopeSelect({ scopes, selected, onChange, he, disabled }: Props) {
    return (
        <label style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 220, maxWidth: 360 }}>
            <span className="label" style={{ margin: 0 }}>{he ? 'מקור / קטגוריה לחיפוש' : 'Search source / category'}</span>
            <select className="input" aria-label={he ? 'מקור או קטגוריה לסימולציה' : 'Simulation source or category'}
                value={selected} onChange={(event) => onChange(event.target.value)} disabled={disabled}>
                <option value="all">{he ? 'כל המקורות' : 'All sources'}</option>
                <optgroup label={he ? 'מקורות' : 'Sources'}>
                    {scopes.filter((scope) => scope.key.startsWith('source:')).map((scope) =>
                        <option key={scope.key} value={scope.key}>{scope.label}</option>)}
                </optgroup>
                <optgroup label={he ? 'קטגוריות Glassix' : 'Glassix categories'}>
                    {scopes.filter((scope) => scope.key.startsWith('category:')).map((scope) =>
                        <option key={scope.key} value={scope.key}>{scope.label}</option>)}
                </optgroup>
            </select>
        </label>
    );
}
