import React, { useEffect, useState, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { getEquipment, getEquipmentEnergy, getTransferSites, listVehicles, transferEquipment } from '../api';
import SiteSelector from './SiteSelector';

// Display year is dynamic based on backend energy summary/items

const EquipmentSection = ({ siteId, canEdit = false }) => {
  const [equipment, setEquipment] = useState([]);
  const [loading, setLoading] = useState(false);
  const [displayLabel, setDisplayLabel] = useState(null);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(25);
  const [total, setTotal] = useState(0);
  const [returned, setReturned] = useState(0);
  const [sortKey, setSortKey] = useState(null);
  const [sortDir, setSortDir] = useState('asc');
  const [transferSites, setTransferSites] = useState([]);
  const [transferSitesLoading, setTransferSitesLoading] = useState(true);
  const [transferInOpen, setTransferInOpen] = useState(false);
  const [sourceSiteId, setSourceSiteId] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [availableVehicles, setAvailableVehicles] = useState([]);
  const [searchingAvailable, setSearchingAvailable] = useState(false);
  const [transferOutId, setTransferOutId] = useState(null);
  const [destinationSiteId, setDestinationSiteId] = useState('');
  const [transferringId, setTransferringId] = useState(null);
  const [transferError, setTransferError] = useState('');
  const [transferSuccess, setTransferSuccess] = useState('');
  // Streamlined: usage and annual/downtime edits moved to Vehicle Details page

  useEffect(() => {
    getTransferSites()
      .then(res => setTransferSites(Array.isArray(res.data) ? res.data : []))
      .catch(err => {
        console.error('Error loading sites for equipment transfer', err);
        setTransferError('Could not load sites for equipment transfers.');
      })
      .finally(() => setTransferSitesLoading(false));
  }, []);

  const fetchAll = useCallback(() => {
    setLoading(true);
    return Promise.all([
      getEquipment(siteId, { page, perPage, sortBy: sortKey, sortDir }),
      getEquipmentEnergy(siteId)
    ])
      .then(([eqRes, energyRes]) => {
        const data = eqRes.data || { items: [], meta: { total: 0, page: 1, per_page: perPage, returned: 0 } };
        setEquipment(Array.isArray(data.items) ? data.items : []);
        const meta = data.meta || {};
        setTotal(meta.total || 0);
        setReturned(meta.returned || (Array.isArray(data.items) ? data.items.length : 0));
        setPage(meta.page || page);
        setPerPage(meta.per_page || perPage);
        const lbl = (energyRes.data && energyRes.data.period_label) || (Array.isArray(data.items) && data.items.length > 0 && data.items[0].period_label) || null;
        setDisplayLabel(lbl);
      })
      .catch(err => console.error('Error loading equipment', err))
      .finally(() => setLoading(false));
  }, [siteId, page, perPage, sortKey, sortDir]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const searchAvailableVehicles = () => {
    if (!sourceSiteId) {
      setTransferError('Select the site to transfer equipment from.');
      return;
    }
    setTransferError('');
    setTransferSuccess('');
    setAvailableVehicles([]);
    setSearchingAvailable(true);
    listVehicles({ page: 1, perPage: 100, siteId: sourceSiteId, search: searchTerm.trim() })
      .then(res => setAvailableVehicles(res.data?.items || []))
      .catch(err => {
        console.error('Error searching equipment to transfer', err);
        setTransferError(err.response?.data?.error || 'Could not search equipment at that site.');
      })
      .finally(() => setSearchingAvailable(false));
  };

  const handleTransfer = async (equipment, destinationId, direction) => {
    const label = equipment.equipment_id ?? equipment.mc_code;
    if (!window.confirm(`Transfer equipment ${label} to the selected site? Its usage history will move with it.`)) return;

    setTransferError('');
    setTransferSuccess('');
    setTransferringId(equipment.id);
    try {
      await transferEquipment(equipment.id, Number(destinationId));
      setTransferSuccess(`Equipment ${label} transferred successfully. Usage history moved with the vehicle.`);
      if (direction === 'in') {
        setAvailableVehicles(items => items.filter(item => item.id !== equipment.id));
      } else {
        setTransferOutId(null);
        setDestinationSiteId('');
      }
      await fetchAll();
    } catch (err) {
      console.error('Equipment transfer failed', err);
      setTransferError(err.response?.data?.error || 'Equipment transfer failed.');
    } finally {
      setTransferringId(null);
    }
  };

  const handleSort = (key) => {
    setSortKey(prev => {
      if (prev === key) { setSortDir(d => d === 'asc' ? 'desc' : 'asc'); return key; }
      setSortDir('asc');
      return key;
    });
  };

  // Streamlined: usage edits handled in Vehicle Details

  return (
    <div style={{ marginTop: '32px' }}>
      {canEdit && (
        <div className="card" style={{ marginBottom: '16px' }}>
          <h4 style={{ marginTop: 0 }}>Transfer Equipment</h4>
          <button
            className="btn"
            disabled={transferSitesLoading}
            onClick={() => {
              setTransferInOpen(open => !open);
              setTransferOutId(null);
              setTransferError('');
              setTransferSuccess('');
            }}
          >
            {transferInOpen ? 'Close Transfer In' : 'Transfer In'}
          </button>
          {transferInOpen && (
            <div style={{ marginTop: 12 }}>
              <p>Select the source site and vehicle. Existing usage history will move with the vehicle.</p>
              <div className="flex-row gap-sm" style={{ flexWrap: 'wrap' }}>
                <label>
                  From site:
                  <SiteSelector
                    id="transfer-source-site"
                    siteOptions={transferSites}
                    value={sourceSiteId}
                    onChange={value => {
                      setSourceSiteId(value ? String(value) : '');
                      setAvailableVehicles([]);
                    }}
                    placeholder="Search source site..."
                    excludeSiteIds={[siteId]}
                    variant="searchable"
                    style={{ width: 260 }}
                  />
                </label>
                <input
                  className="input"
                  placeholder="Search equipment ID or MC code"
                  value={searchTerm}
                  onChange={e => setSearchTerm(e.target.value)}
                />
                <button className="btn btn-secondary" disabled={searchingAvailable} onClick={searchAvailableVehicles}>
                  {searchingAvailable ? 'Searching...' : 'Find Equipment'}
                </button>
              </div>
              {availableVehicles.map(vehicle => (
                <div key={vehicle.id} className="flex-row gap-sm" style={{ alignItems: 'center', marginTop: 8 }}>
                  <span>
                    ID {vehicle.equipment_id ?? '—'} · MC {vehicle.mc_code}
                    {vehicle.catalog?.description ? ` · ${vehicle.catalog.description}` : ''}
                  </span>
                  <button
                    className="btn"
                    disabled={transferringId === vehicle.id}
                    onClick={() => handleTransfer(vehicle, siteId, 'in')}
                  >
                    {transferringId === vehicle.id ? 'Transferring...' : 'Transfer to this site'}
                  </button>
                </div>
              ))}
              {!searchingAvailable && sourceSiteId && availableVehicles.length === 0 && (
                <p>No matching equipment found at the selected site.</p>
              )}
            </div>
          )}
          {transferOutId != null && (
            <div className="flex-row gap-sm" style={{ alignItems: 'center', marginTop: 12, flexWrap: 'wrap' }}>
              <label>
                Transfer to:
                <SiteSelector
                  id="transfer-destination-site"
                  siteOptions={transferSites}
                  value={destinationSiteId}
                  onChange={value => setDestinationSiteId(value ? String(value) : '')}
                  placeholder="Search destination site..."
                  excludeSiteIds={[siteId]}
                  variant="searchable"
                  style={{ width: 260 }}
                />
              </label>
              <button
                className="btn"
                disabled={!destinationSiteId || transferringId === transferOutId}
                onClick={() => {
                  const equipmentToTransfer = equipment.find(item => item.id === transferOutId);
                  if (equipmentToTransfer) handleTransfer(equipmentToTransfer, destinationSiteId, 'out');
                }}
              >
                {transferringId === transferOutId ? 'Transferring...' : 'Confirm Transfer Out'}
              </button>
              <button className="btn btn-secondary" onClick={() => setTransferOutId(null)}>Cancel</button>
              <span>Usage history will move with the vehicle.</span>
            </div>
          )}
          {transferError && <p role="alert" style={{ color: '#b00020' }}>{transferError}</p>}
          {transferSuccess && <p role="status">{transferSuccess}</p>}
        </div>
      )}

      {/* Pagination controls */}
      <div className="flex-row gap-sm" style={{ alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap' }}>
        <span>Showing {total === 0 ? 0 : ((page - 1) * perPage + 1)}–{(page - 1) * perPage + returned} of {total}</span>
        <div className="flex-row gap-sm">
          <button className="btn" disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}>Prev</button>
          <button className="btn" disabled={(page * perPage) >= total} onClick={() => setPage(p => p + 1)}>Next</button>
        </div>
        <div className="flex-row gap-sm">
          <label>Per page</label>
          <select className="input" value={perPage} onChange={e => { setPage(1); setPerPage(parseInt(e.target.value, 10)); }}>
            <option value={25}>25</option>
            <option value={50}>50</option>
            <option value={100}>100</option>
            <option value={250}>250</option>
          </select>
        </div>
      </div>

      {loading ? (
        <p>Loading equipment...</p>
      ) : equipment.length === 0 ? (
        <p>No equipment yet.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              {[['equipment_id','Identifier'],['mc_code','MC Code'],['description','Description'],['department_id','Department'],['last_year_miles',`Miles (${displayLabel ?? '—'})`],['energy_per_mile','Energy/mi'],['miles_source','Miles Source'],['daily_avg_kwh','Daily Avg kWh'],['daily_max_kwh','Daily Max kWh'],['avg_power_kw','Avg kW']].map(([key, label]) => (
                <th key={key} style={{ borderBottom: '1px solid #ddd', cursor: 'pointer', userSelect: 'none', whiteSpace: 'nowrap' }}
                  title={key === 'daily_max_kwh' ? 'Max daily energy observed across months' : undefined}
                  onClick={() => handleSort(key)}>
                  {label}{key === 'daily_max_kwh' && <> <span className="badge">Max</span></>}
                  {' '}{sortKey === key ? (sortDir === 'asc' ? '▲' : '▼') : <span style={{ opacity: 0.3 }}>▲</span>}
                </th>
              ))}
              <th style={{ borderBottom: '1px solid #ddd' }}>Details</th>
              {canEdit && <th style={{ borderBottom: '1px solid #ddd' }}>Transfer</th>}
            </tr>
          </thead>
          <tbody>
            {equipment.map(eq => {
              const milesVal = eq.last_year_miles;
              const editMiles = (milesVal != null && !Number.isNaN(milesVal)) ? Number(milesVal).toLocaleString(undefined) : '';
              return (
                <tr key={eq.id}>
                  <td>{eq.equipment_id ?? '—'}</td>
                  <td>{eq.mc_code}</td>
                  <td>{eq.catalog?.description || '—'}</td>
                  <td>{eq.department_id ?? '—'}</td>
                  <td>{editMiles}</td>
                  <td>{(() => {
                    const cat = eq.catalog?.category;
                    if (!cat) return '—';
                    const epm = cat.energy_per_mile;
                    const mpk = cat.miles_per_kwh;
                    const val = (epm != null && epm > 0) ? epm : (mpk != null && mpk > 0 ? (1/mpk) : null);
                    return val != null ? Number(val).toFixed(3) : '—';
                  })()}</td>
                  <td>{eq.miles_source || '—'}</td>
                  <td>{eq.daily_avg_kwh != null ? eq.daily_avg_kwh.toFixed(2) : '—'}</td>
                  <td title="Maximum daily energy observed across months">{eq.daily_max_kwh != null ? eq.daily_max_kwh.toFixed(2) : '—'}</td>
                  <td>{eq.avg_power_kw != null ? eq.avg_power_kw.toFixed(2) : '—'}</td>
                  <td>
                    <Link className="btn btn-secondary" to={`/vehicle/${eq.id}`}>Details</Link>
                  </td>
                  {canEdit && (
                    <td>
                      <button
                        className="btn btn-secondary"
                        onClick={() => {
                          setTransferOutId(eq.id);
                          setDestinationSiteId('');
                          setTransferInOpen(false);
                          setTransferError('');
                          setTransferSuccess('');
                        }}
                      >
                        Transfer out
                      </button>
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      )
      }
    </div>
  )
}
export default EquipmentSection;
