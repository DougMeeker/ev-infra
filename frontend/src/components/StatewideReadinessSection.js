import React, { useEffect, useMemo, useState } from 'react';
import { getAggregateMetrics, getChargers } from '../api';

const METRICS_LIMIT = 1000000;

function toNumber(value) {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

function formatGap(gap) {
  const absGap = Math.abs(gap).toFixed(1);
  if (gap >= 0) {
    return { text: `+${absGap} kW surplus`, color: '#28a745' };
  }
  return { text: `${absGap} kW needed`, color: '#dc3545' };
}

export default function StatewideReadinessSection({ hours = 8, title, description }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [metricsRows, setMetricsRows] = useState([]);
  const [chargers, setChargers] = useState([]);

  const defaultTitle = hours === 8
    ? '(Overnight, 6.7-19 kW chargers)'
    : hours === 2
      ? '(Fast, 150-350 kW chargers)'
      : `${hours}-Hour Charging`;

  const displayTitle = title || defaultTitle;
  const displayDescription = description || `* ${hours}-hour statewide scenario using all vehicles and chargers.`;

  useEffect(() => {
    let active = true;

    (async () => {
      setLoading(true);
      setError('');
      try {
        const [metricsRes, chargersRes] = await Promise.all([
          getAggregateMetrics({ limit: METRICS_LIMIT, order: 'desc', sort: 'available_capacity_kw' }),
          getChargers(),
        ]);

        if (!active) return;

        setMetricsRows(metricsRes.data?.data || []);
        setChargers(chargersRes.data || []);
      } catch (err) {
        console.error('Error loading statewide readiness data:', err);
        if (!active) return;
        setError('Failed to load statewide readiness data.');
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
    };
  }, []);

  const stats = useMemo(() => {
    const siteCount = metricsRows.length;
    const vehicleCount = metricsRows.reduce((sum, row) => sum + toNumber(row.vehicle_count), 0);

    // Home aggregate rows expose site_daily_max_kwh; sum as a statewide concurrent-demand proxy.
    const peakConcurrentKwh = metricsRows.reduce(
      (sum, row) => sum + toNumber(row.site_peak_concurrent_kwh ?? row.site_daily_max_kwh),
      0
    );

    const relevantChargers = hours === 8
      ? chargers.filter((c) => toNumber(c.kw) > 0 && toNumber(c.kw) <= 19)
      : hours === 2
        ? chargers.filter((c) => toNumber(c.kw) > 19)
        : chargers.filter((c) => toNumber(c.kw) > 0);

    const totalPlannedKw = relevantChargers.reduce((sum, c) => sum + toNumber(c.kw), 0);
    const installedKw = relevantChargers.reduce(
      (sum, c) => sum + (c.date_installed ? toNumber(c.kw) : 0),
      0
    );

    const totalChargerPorts = relevantChargers.reduce((sum, c) => sum + (toNumber(c.port_count) || 1), 0);
    const installedChargerPorts = relevantChargers.reduce(
      (sum, c) => sum + (c.date_installed ? (toNumber(c.port_count) || 1) : 0),
      0
    );

    const requiredKw = hours > 0 ? peakConcurrentKwh / hours : 0;
    const progressInstalled = requiredKw > 0 ? Math.min((installedKw / requiredKw) * 100, 100) : 0;
    const progressPlanned = requiredKw > 0 ? Math.min((totalPlannedKw / requiredKw) * 100, 100) : 0;

    return {
      siteCount,
      vehicleCount,
      peakConcurrentKwh,
      totalPlannedKw,
      installedKw,
      totalChargerPorts,
      installedChargerPorts,
      requiredKw,
      progressInstalled,
      progressPlanned,
      installedGap: installedKw - requiredKw,
      plannedGap: totalPlannedKw - requiredKw,
    };
  }, [chargers, hours, metricsRows]);

  if (loading) {
    return (
      <div className="details-section">
        <h4>{hours} Hr Statewide Readiness</h4>
        <div className="skeleton sk-line" style={{ width: '60%', marginBottom: 8 }} />
        <div className="skeleton sk-line" style={{ width: '80%', marginBottom: 8 }} />
      </div>
    );
  }

  if (error) {
    return (
      <div className="details-section">
        <h4>{hours} Hr Statewide Readiness</h4>
        <p style={{ color: '#dc3545', margin: 0 }}>{error}</p>
      </div>
    );
  }

  if (stats.peakConcurrentKwh <= 0) {
    return (
      <div className="details-section">
        <h4>{hours} Hr Statewide Readiness</h4>
        <p style={{ color: '#888', margin: 0 }}>Statewide energy demand data is not available.</p>
      </div>
    );
  }

  const gapInstalledDisplay = formatGap(stats.installedGap);
  const gapPlannedDisplay = formatGap(stats.plannedGap);

  return (
    <div className="details-section">
      <h4>{hours} Hr Statewide Readiness</h4>
      <h5 style={{ margin: '0 0 12px 0', fontSize: '0.95rem', fontWeight: '600' }}>
        {displayTitle}
      </h5>

      <div style={{ fontSize: '0.9rem', marginBottom: '16px' }}>
        <div style={{ marginBottom: '4px' }}>
          <strong>Sites Included:</strong> {stats.siteCount.toLocaleString()}
        </div>
        <div style={{ marginBottom: '4px' }}>
          <strong>Vehicles Included:</strong> {stats.vehicleCount.toLocaleString()}
        </div>
        <div style={{ marginBottom: '4px' }}>
          <strong>Peak Concurrent Energy:</strong> {stats.peakConcurrentKwh.toFixed(1)} kWh
        </div>
        {stats.vehicleCount > 0 && (
          <>
            <div style={{ marginBottom: '4px' }}>
              <strong>Installed Charger Ports:</strong> {stats.installedChargerPorts.toLocaleString()} / {stats.vehicleCount.toLocaleString()}
              <span style={{ color: '#6c757d', marginLeft: '8px' }}>
                ({(stats.installedChargerPorts / stats.vehicleCount).toFixed(2)} per vehicle)
              </span>
            </div>
            {stats.totalChargerPorts > stats.installedChargerPorts && (
              <div style={{ marginBottom: '4px' }}>
                <strong>Planned Charger Ports:</strong> {stats.totalChargerPorts.toLocaleString()} / {stats.vehicleCount.toLocaleString()}
                <span style={{ color: '#6c757d', marginLeft: '8px' }}>
                  ({(stats.totalChargerPorts / stats.vehicleCount).toFixed(2)} per vehicle)
                </span>
              </div>
            )}
          </>
        )}
      </div>

      <div style={{ padding: '12px', backgroundColor: '#f8f9fa', borderRadius: '4px' }}>
        <div className="detail-pairs" style={{ fontSize: '0.9rem' }}>
          <div><span>Required Capacity:</span><strong>{stats.requiredKw.toFixed(1)} kW</strong></div>
          <div><span>Installed:</span><strong>{stats.installedKw.toFixed(1)} kW ({stats.progressInstalled.toFixed(0)}%)</strong></div>
          <div><span></span><strong style={{ color: gapInstalledDisplay.color }}>{gapInstalledDisplay.text}</strong></div>
          <div><span>Planned Total:</span><strong>{stats.totalPlannedKw.toFixed(1)} kW ({stats.progressPlanned.toFixed(0)}%)</strong></div>
          <div><span></span><strong style={{ color: gapPlannedDisplay.color }}>{gapPlannedDisplay.text}</strong></div>
        </div>

        <div style={{ marginTop: '8px' }}>
          <div style={{ height: '8px', backgroundColor: '#e9ecef', borderRadius: '4px', overflow: 'hidden' }}>
            <div
              style={{
                width: `${stats.progressInstalled}%`,
                height: '100%',
                backgroundColor: stats.progressInstalled >= 100 ? '#28a745' : '#ffc107',
                transition: 'width 0.3s ease',
              }}
            />
          </div>
          <div style={{ fontSize: '0.75rem', color: '#6c757d', marginTop: '4px' }}>
            Installed statewide capacity progress
          </div>
        </div>
      </div>

      <div style={{ marginTop: '12px', fontSize: '0.85rem', color: '#6c757d', fontStyle: 'italic' }}>
        {displayDescription}
      </div>
    </div>
  );
}
