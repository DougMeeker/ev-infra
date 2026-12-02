import React, { useEffect, useState, useRef, useCallback } from 'react';
import { getSites } from '../api';

/**
 * Reusable site selector component with search functionality
 * @param {Object} props
 * @param {string} props.id - Optional ID for the site selector input
 * @param {Array} props.siteOptions - Optional list of sites to use instead of loading all sites
 * @param {string|number|null} props.value - Currently selected site ID
 * @param {Function} props.onChange - Callback when selection changes (siteId)
 * @param {string} props.placeholder - Placeholder text for empty selection
 * @param {boolean} props.disabled - Whether the selector is disabled
 * @param {boolean} props.autoFocus - Focus the selector input after it loads
 * @param {Array} props.excludeSiteIds - Array of site IDs to exclude from the list
 * @param {string} props.variant - Display variant: 'dropdown' (default) or 'searchable'
 * @param {number} props.size - For dropdown variant, the visible size (default 1)
 * @param {Object} props.style - Additional styles to apply to container
 */
export default function SiteSelector({ 
    id,
    siteOptions,
    value, 
    onChange, 
    placeholder = '-- Select a site --',
    disabled = false,
    autoFocus = false,
    excludeSiteIds = [],
    variant = 'dropdown', // 'dropdown' or 'searchable'
    size = 1,
    style = {}
}) {
    const [sites, setSites] = useState([]);
    const [loading, setLoading] = useState(true);
    const [search, setSearch] = useState('');
    const [showDropdown, setShowDropdown] = useState(false);
    const wrapRef = useRef(null);
    const inputRef = useRef(null);
    const [dropRect, setDropRect] = useState(null);

    const recalcRect = useCallback(() => {
        if (wrapRef.current) {
            const r = wrapRef.current.getBoundingClientRect();
            const viewportHeight = window.innerHeight || document.documentElement.clientHeight;
            const margin = 8;
            const maxHeight = 300;
            const spaceBelow = Math.max(0, viewportHeight - r.bottom - margin);
            const spaceAbove = Math.max(0, r.top - margin);
            const openAbove = spaceBelow < maxHeight && spaceAbove > spaceBelow;

            setDropRect({
                top: openAbove ? undefined : r.bottom + 2,
                bottom: openAbove ? viewportHeight - r.top + 2 : undefined,
                left: r.left,
                width: r.width,
                maxHeight: Math.min(maxHeight, openAbove ? spaceAbove : spaceBelow)
            });
        }
    }, []);

    const excludeKey = excludeSiteIds.join(',');
    useEffect(() => {
        const excludedIds = new Set(excludeKey.split(',').filter(Boolean));
        if (Array.isArray(siteOptions)) {
            const filtered = siteOptions
                .slice()
                .sort((a, b) => (a.name || '').localeCompare(b.name || ''))
                .filter(s => !excludedIds.has(String(s.id)));
            setSites(filtered);
            setLoading(false);
            return;
        }

        setLoading(true);
        getSites()
            .then(res => {
                const allSites = res.data || [];
                // Sort alphabetically by name
                allSites.sort((a, b) => (a.name || '').localeCompare(b.name || ''));
                // Filter out excluded sites
                const filtered = allSites.filter(s => !excludedIds.has(String(s.id)));
                setSites(filtered);
            })
            .catch(err => {
                console.error('Error loading sites:', err);
                setSites([]);
            })
            .finally(() => setLoading(false));
    }, [excludeKey, siteOptions]);

    useEffect(() => {
        if (autoFocus && !loading && variant === 'searchable') {
            inputRef.current?.focus();
        }
    }, [autoFocus, loading, variant]);

    useEffect(() => {
        if (!showDropdown) return undefined;
        const updatePosition = () => recalcRect();
        window.addEventListener('resize', updatePosition);
        window.addEventListener('scroll', updatePosition, true);
        return () => {
            window.removeEventListener('resize', updatePosition);
            window.removeEventListener('scroll', updatePosition, true);
        };
    }, [showDropdown, recalcRect]);

    const filteredSites = sites.filter(site => {
        if (!search) return true;
        const searchLower = search.toLowerCase();
        return (
            (site.name || '').toLowerCase().includes(searchLower) ||
            (site.address || '').toLowerCase().includes(searchLower) ||
            (site.city || '').toLowerCase().includes(searchLower)
        );
    });

    const selectedSite = sites.find(s => s.id === Number(value));
    const displayName = selectedSite ? `${selectedSite.name}` : '';

    if (loading) {
        return <div style={{ padding: '8px', color: 'var(--muted)', ...style }}>Loading sites...</div>;
    }

    // Searchable variant (autocomplete style)
    if (variant === 'searchable') {
        return (
            <div ref={wrapRef} style={{ position: 'relative', ...style }}>
                <input
                    ref={inputRef}
                    id={id}
                    className="input"
                    placeholder={placeholder}
                    value={showDropdown ? search : displayName}
                    onChange={e => {
                        setSearch(e.target.value);
                        setShowDropdown(true);
                        recalcRect();
                    }}
                    onFocus={() => {
                        setSearch('');
                        setShowDropdown(true);
                        recalcRect();
                    }}
                    onBlur={() => setTimeout(() => setShowDropdown(false), 200)}
                    disabled={disabled}
                />
                {showDropdown && dropRect && (
                    <div style={{
                        position: 'fixed',
                        top: dropRect.top,
                        bottom: dropRect.bottom,
                        left: dropRect.left,
                        width: dropRect.width,
                        maxHeight: dropRect.maxHeight,
                        overflowY: 'auto',
                        backgroundColor: 'var(--card)',
                        border: '1px solid var(--card-border)',
                        borderRadius: '4px',
                        boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
                        zIndex: 10000
                    }}>
                        {filteredSites.length === 0 ? (
                            <div style={{ padding: '12px', color: 'var(--muted)', textAlign: 'center' }}>
                                No sites found
                            </div>
                        ) : (
                            filteredSites.map(s => (
                                <div
                                    key={s.id}
                                    onClick={() => {
                                        onChange(s.id);
                                        setSearch('');
                                        setShowDropdown(false);
                                    }}
                                    style={{
                                        padding: '10px 12px',
                                        cursor: 'pointer',
                                        backgroundColor: Number(value) === s.id ? 'var(--table-row-hover)' : 'var(--card)',
                                        borderBottom: '1px solid var(--card-border)',
                                        transition: 'background-color 0.15s'
                                    }}
                                    onMouseEnter={e => e.target.style.backgroundColor = 'var(--table-row-hover)'}
                                    onMouseLeave={e => e.target.style.backgroundColor = Number(value) === s.id ? 'var(--table-row-hover)' : 'var(--card)'}
                                >
                                    <div style={{ fontWeight: '500' }}>{s.name}</div>
                                    {s.address && (
                                        <div style={{ fontSize: '0.85em', color: 'var(--muted)' }}>
                                            {s.address}{s.city ? `, ${s.city}` : ''}
                                        </div>
                                    )}
                                </div>
                            ))
                        )}
                    </div>
                )}
            </div>
        );
    }

    // Standard dropdown variant
    return (
        <div style={style}>
            {size > 1 && (
                <input
                    type="text"
                    className="input"
                    placeholder="Type to search sites..."
                    value={search}
                    onChange={e => setSearch(e.target.value)}
                    style={{ marginBottom: '8px', width: '100%' }}
                    disabled={disabled}
                />
            )}
            <select
                id={id}
                className="input"
                value={value || ''}
                onChange={e => onChange(e.target.value ? parseInt(e.target.value, 10) : null)}
                disabled={disabled}
                size={size}
                style={{ width: '100%' }}
            >
                <option value="">{placeholder}</option>
                {filteredSites.map(site => (
                    <option key={site.id} value={site.id}>
                        {site.name}{site.address ? ` - ${site.address}` : ''}{site.city ? `, ${site.city}` : ''}
                    </option>
                ))}
            </select>
        </div>
    );
}
