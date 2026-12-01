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
    const fleetSites = metricsRows.filter((row) => toNumber(row.vehicle_count) > 0);
    const sitesWithEnergyData = fleetSites.filter(
      (row) => toNumber(row.site_peak_concurrent_kwh) > 0
    );
    const sitesWithEnergyDataIds = new Set(sitesWithEnergyData.map((row) => String(row.site_id)));
    const vehicleCount = sitesWithEnergyData.reduce((sum, row) => sum + toNumber(row.vehicle_count), 0);
    const peakConcurrentKwh = sitesWithEnergyData.reduce(
      (sum, row) => sum + toNumber(row.site_peak_concurrent_kwh),
      0
    );

    const relevantChargers = hours === 8
      ? chargers.filter((c) => sitesWithEnergyDataIds.has(String(c.site_id)) && toNumber(c.kw) > 0 && toNumber(c.kw) <= 19)
      : hours === 2
        ? chargers.filter((c) => sitesWithEnergyDataIds.has(String(c.site_id)) && toNumber(c.kw) > 19)
        : chargers.filter((c) => sitesWithEnergyDataIds.has(String(c.site_id)) && toNumber(c.kw) > 0);

    const totalKnownKw = relevantChargers.reduce((sum, c) => sum + toNumber(c.kw), 0);
    const installedKw = relevantChargers.reduce(
      (sum, c) => sum + (c.date_installed ? toNumber(c.kw) : 0),
      0
    );
    const installedKwBySite = new Map();
    relevantChargers.forEach((charger) => {
      if (!charger.date_installed) return;
      const siteId = String(charger.site_id);
      installedKwBySite.set(siteId, (installedKwBySite.get(siteId) || 0) + toNumber(charger.kw));
    });

    const totalChargerPorts = relevantChargers.reduce((sum, c) => sum + (toNumber(c.port_count) || 1), 0);
    const installedChargerPorts = relevantChargers.reduce(
      (sum, c) => sum + (c.date_installed ? (toNumber(c.port_count) || 1) : 0),
      0
    );

    const requiredKw = hours > 0 ? peakConcurrentKwh / hours : 0;
    const sitesMeetingInstalledDemand = sitesWithEnergyData.filter(
      (site) => hours > 0
        && (installedKwBySite.get(String(site.site_id)) || 0) >= toNumber(site.site_peak_concurrent_kwh) / hours
    ).length;
    const progressInstalled = requiredKw > 0 ? Math.min((installedKw / requiredKw) * 100, 100) : 0;
    const progressKnown = requiredKw > 0 ? Math.min((totalKnownKw / requiredKw) * 100, 100) : 0;

    return {
      siteCount,
      fleetSiteCount: fleetSites.length,
      sitesWithEnergyData: sitesWithEnergyData.length,
      sitesMissingEnergyData: fleetSites.length - sitesWithEnergyData.length,
      sitesWithoutVehicles: siteCount - fleetSites.length,
      sitesMeetingInstalledDemand,
      siteCoverage: sitesWithEnergyData.length > 0
        ? (sitesMeetingInstalledDemand / sitesWithEnergyData.length) * 100
        : 0,
      vehicleCount,
      peakConcurrentKwh,
      totalKnownKw,
      installedKw,
      totalChargerPorts,
      installedChargerPorts,
      requiredKw,
      progressInstalled,
      progressKnown,
      installedGap: installedKw - requiredKw,
      knownGap: totalKnownKw - requiredKw,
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

  if (stats.sitesWithEnergyData === 0) {
    return (
      <div className="details-section">
        <h4>{hours} Hr Statewide Readiness</h4>
        <p style={{ color: '#888', margin: 0 }}>
          No fleet sites have usable Peak Concurrent kWh data. Fleet sites missing energy data: {stats.sitesMissingEnergyData} of {stats.fleetSiteCount}; sites without fleet vehicles: {stats.sitesWithoutVehicles}.
        </p>
      </div>
    );
  }

  const gapInstalledDisplay = formatGap(stats.installedGap);
  const gapKnownDisplay = formatGap(stats.knownGap);

  return (
    <div className="details-section">
      <h4>{hours} Hr Statewide Readiness</h4>
      <h5 style={{ margin: '0 0 12px 0', fontSize: '0.95rem', fontWeight: '600' }}>
        {displayTitle}
      </h5>

      <div style={{ fontSize: '0.9rem', marginBottom: '16px' }}>
        <div style={{ marginBottom: '4px' }}>
          <strong>Fleet sites with energy data:</strong> {stats.sitesWithEnergyData.toLocaleString()} / {stats.fleetSiteCount.toLocaleString()}
        </div>
        <div style={{ marginBottom: '4px' }}>
          <strong>Fleet sites missing energy data:</strong> {stats.sitesMissingEnergyData.toLocaleString()}
        </div>
        <div style={{ marginBottom: '4px' }}>
          <strong>Sites without fleet vehicles:</strong> {stats.sitesWithoutVehicles.toLocaleString()} (excluded)
        </div>
        <div style={{ marginBottom: '4px' }}>
          <strong>Vehicles Included:</strong> {stats.vehicleCount.toLocaleString()}
        </div>
        <div style={{ marginBottom: '4px' }}>
          <strong>Peak Concurrent Energy:</strong> {stats.peakConcurrentKwh.toFixed(1)} kWh
        </div>
        <div style={{ marginBottom: '4px' }}>
          <strong>Sites meeting installed demand:</strong> {stats.sitesMeetingInstalledDemand.toLocaleString()} / {stats.sitesWithEnergyData.toLocaleString()} ({stats.siteCoverage.toFixed(0)}%)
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
                <strong>Total Known Charger Ports:</strong> {stats.totalChargerPorts.toLocaleString()} / {stats.vehicleCount.toLocaleString()}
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
          <div><span>Total Known:</span><strong>{stats.totalKnownKw.toFixed(1)} kW ({stats.progressKnown.toFixed(0)}%)</strong></div>
          <div><span></span><strong style={{ color: gapKnownDisplay.color }}>{gapKnownDisplay.text}</strong></div>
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
        {' '}Statewide totals sum sites with usable energy data; they do not represent capacity that can be transferred between sites. Total Known includes installed and not-yet-installed chargers.
      </div>
    </div>
  );
}
