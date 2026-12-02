import React, { useEffect, useState, useCallback, useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  getDepartments,
  createDepartment,
  updateDepartment,
  deleteDepartment,
  assignDepartmentSite,
} from '../api';
import SiteSelector from '../components/SiteSelector';
import { useAuth } from '../AuthProvider';

// ─── Create form ─────────────────────────────────────────────────────────────
function CreateForm({ onCreate }) {
  const [form, setForm] = useState({ district: '', unit: '', unit_name: '' });
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.value }));

  const handleSubmit = (e) => {
    e.preventDefault();
    const district = parseInt(form.district, 10);
    const unit     = parseInt(form.unit, 10);
    if (Number.isNaN(district) || Number.isNaN(unit)) { alert('District and Unit must be integers.'); return; }
    setSaving(true);
    createDepartment({ district, unit, unit_name: form.unit_name.trim() })
      .then(res => { onCreate(res.data); setForm({ district: '', unit: '', unit_name: '' }); })
      .catch(err => alert(err.response?.data?.error || 'Failed to create'))
      .finally(() => setSaving(false));
  };

  return (
    <form onSubmit={handleSubmit} className="flex-row gap-sm" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
      <div className="form-group" style={{ margin: 0 }}>
        <label>District</label>
        <input className="input" style={{ width: 80 }} placeholder="e.g. 1" value={form.district} onChange={set('district')} required />
      </div>
      <div className="form-group" style={{ margin: 0 }}>
        <label>Unit</label>
        <input className="input" style={{ width: 80 }} placeholder="e.g. 22" value={form.unit} onChange={set('unit')} required />
      </div>
      <div className="form-group" style={{ margin: 0, flex: 1, minWidth: 200 }}>
        <label>Unit Name</label>
        <input className="input" style={{ width: '100%' }} placeholder="Unit name" value={form.unit_name} onChange={set('unit_name')} required />
      </div>
      <button className="btn" type="submit" disabled={saving}>{saving ? 'Saving…' : 'Create'}</button>
    </form>
  );
}

// ─── Main page ────────────────────────────────────────────────────────────────
const PAGE_SIZES = [25, 50, 100];

const DepartmentsManager = () => {
  // Filter state
  const [q, setQ]               = useState('');
  const [district, setDistrict] = useState('');
  const [unassigned, setUnassigned] = useState(false);
  const [hasEquipment, setHasEquipment] = useState(false);
  const [perPage, setPerPage]   = useState(50);
  const [page, setPage]         = useState(1);

  const { isAuthenticated, role } = useAuth();
  const canEdit = useMemo(() => isAuthenticated && (role === 'admin' || role === 'hq'), [isAuthenticated, role]);

  // Data
  const [rows, setRows]   = useState([]);
  const [meta, setMeta]   = useState({ total: 0, page: 1, per_page: 50, returned: 0 });
  const [loading, setLoading] = useState(false);

  // UI state
  const [editId, setEditId]       = useState(null);   // row being edited
  const [editForm, setEditForm]   = useState({});     // draft values
  const [savingId, setSavingId]   = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [assigningId, setAssigningId] = useState(null); // row open for site search
  const [showCreate, setShowCreate] = useState(false);

  const load = useCallback((opts = {}) => {
    setLoading(true);
    getDepartments({
      q:          opts.q          ?? q,
      page:       opts.page       ?? page,
      perPage:    opts.perPage    ?? perPage,
      unassigned: opts.unassigned ?? unassigned,
      hasEquipment: opts.hasEquipment ?? hasEquipment,
      district:   opts.district   ?? district,
    })
      .then(res => {
        setRows(res.data.items || []);
        setMeta(res.data.meta || {});
      })
      .catch(err => console.error('Load departments failed', err))
      .finally(() => setLoading(false));
  }, [q, page, perPage, unassigned, hasEquipment, district]);

  useEffect(() => { load(); }, [load]);

  // ── filter handlers ──────────────────────────────────────────────────────
  const applyFilters = (overrides = {}) => {
    const newPage = 1;
    setPage(newPage);
    load({ page: newPage, ...overrides });
  };

  const handleSearch = (e) => {
    e.preventDefault();
    applyFilters({ q, district, unassigned, hasEquipment });
  };

  const clearFilters = () => {
    setQ(''); setDistrict(''); setUnassigned(false); setHasEquipment(false); setPage(1);
    load({ q: '', district: '', unassigned: false, hasEquipment: false, page: 1 });
  };

  // ── CRUD ─────────────────────────────────────────────────────────────────
  const startEdit = (row) => {
    setEditId(row.id);
    setEditForm({ district: row.district, unit: row.unit, unit_name: row.unit_name });
    setAssigningId(null);
  };
  const cancelEdit = () => { setEditId(null); setEditForm({}); };

  const saveEdit = (id) => {
    const district_v = parseInt(editForm.district, 10);
    const unit_v     = parseInt(editForm.unit, 10);
    if (Number.isNaN(district_v) || Number.isNaN(unit_v)) { alert('District and Unit must be integers.'); return; }
    setSavingId(id);
    updateDepartment(id, { district: district_v, unit: unit_v, unit_name: editForm.unit_name })
      .then(res => {
        setRows(prev => prev.map(r => r.id === id ? res.data : r));
        setEditId(null);
      })
      .catch(err => alert(err.response?.data?.error || 'Update failed'))
      .finally(() => setSavingId(null));
  };

  const handleDelete = (id) => {
    if (!window.confirm('Delete this department? This cannot be undone.')) return;
    setDeletingId(id);
    deleteDepartment(id)
      .then(() => { setRows(prev => prev.filter(r => r.id !== id)); setMeta(m => ({ ...m, total: m.total - 1 })); })
      .catch(err => alert(err.response?.data?.error || 'Delete failed'))
      .finally(() => setDeletingId(null));
  };

  const handleSiteSelect = (deptId, site) => {
    assignDepartmentSite(deptId, site.id)
      .then(res => { setRows(prev => prev.map(r => r.id === deptId ? res.data : r)); setAssigningId(null); })
      .catch(err => alert(err.response?.data?.error || 'Assign failed'));
  };

  const handleClearSite = (deptId) => {
    assignDepartmentSite(deptId, null)
      .then(res => setRows(prev => prev.map(r => r.id === deptId ? res.data : r)))
      .catch(err => alert(err.response?.data?.error || 'Clear failed'));
  };

  const handleCreated = (newRow) => {
    setRows(prev => [newRow, ...prev]);
    setMeta(m => ({ ...m, total: m.total + 1 }));
  };

  // ── Pagination ────────────────────────────────────────────────────────────
  const totalPages = Math.max(1, Math.ceil(meta.total / meta.per_page));

  const goToPage = (p) => {
    const clamped = Math.max(1, Math.min(totalPages, p));
    setPage(clamped);
    load({ page: clamped });
  };

  // ── Edit form helpers ─────────────────────────────────────────────────────
  const setEF = (k) => (e) => setEditForm(f => ({ ...f, [k]: e.target.value }));

  return (
    <div className="container" style={{ paddingTop: 24, paddingBottom: 40 }}>
      <div className="flex-row justify-between align-center" style={{ marginBottom: 16 }}>
        <h2 className="page-header" style={{ margin: 0 }}>Departments</h2>
        {canEdit && (
        <button className="btn" onClick={() => setShowCreate(v => !v)}>
          {showCreate ? 'Cancel' : '+ New Department'}
        </button>
        )}
      </div>

      {/* ── Create card ── */}
      {showCreate && (
        <div className="card" style={{ marginBottom: 16 }}>
          <h4 style={{ marginTop: 0 }}>Create Department</h4>
          <CreateForm onCreate={(row) => { handleCreated(row); setShowCreate(false); }} />
        </div>
      )}

      {/* ── Filter bar ── */}
      <div className="card" style={{ marginBottom: 16 }}>
        <form onSubmit={handleSearch}>
          <div className="flex-row gap-md" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div className="form-group" style={{ margin: 10, flex: 1 }}>
              <label>Search (code or name)</label>
              <input className="input" style={{ width: '100%' }} placeholder="e.g. 01-0022  or  TRAINING" value={q} onChange={e => setQ(e.target.value)} />
            </div>
            <div className="form-group" style={{ margin: 10 }}>
              <label>District</label>
              <input className="input" style={{ width: '100%' }} placeholder="All" value={district} onChange={e => setDistrict(e.target.value)} />
            </div>
            <div className="form-group" style={{ margin: 10 }}>
              <label>Per page</label>
              <select className="input" value={perPage} onChange={e => { setPerPage(Number(e.target.value)); setPage(1); }}>
                {PAGE_SIZES.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
            </div>
            <div className="form-group" style={{ margin: 10, display: 'flex', alignItems: 'center', gap: 5 }}>
              <label htmlFor="unassigned" style={{ cursor: 'pointer' }}>Unassigned only</label>
              <input type="checkbox" id="unassigned" checked={unassigned} onChange={e => setUnassigned(e.target.checked)} style={{ marginTop: 6 }} />
            </div>
            <div className="form-group" style={{ margin: 10, display: 'flex', alignItems: 'center', gap: 5 }}>
              <label htmlFor="has-equipment" style={{ cursor: 'pointer' }}>Has equipment assigned</label>
              <input type="checkbox" id="has-equipment" checked={hasEquipment} onChange={e => setHasEquipment(e.target.checked)} style={{ marginTop: 6 }} />
            </div>
            <button className="btn" type="submit" disabled={loading}>Search</button>
            <button className="btn btn-secondary" type="button" onClick={clearFilters}>Clear</button>
          </div>
        </form>
      </div>

      {/* ── Pagination controls ── */}
      <div className="flex-row gap-sm align-center" style={{ marginBottom: 10 }}>
        <span style={{ fontSize: '0.85rem', color: '#666' }}>
          {meta.total.toLocaleString()} departments &nbsp;·&nbsp; page {meta.page} of {totalPages}
        </span>
        <button className="btn btn-secondary" disabled={page <= 1}       onClick={() => goToPage(1)}>First</button>
        <button className="btn btn-secondary" disabled={page <= 1}       onClick={() => goToPage(page - 1)}>Prev</button>
        <button className="btn btn-secondary" disabled={page >= totalPages} onClick={() => goToPage(page + 1)}>Next</button>
        <button className="btn btn-secondary" disabled={page >= totalPages} onClick={() => goToPage(totalPages)}>Last</button>
      </div>

      {/* ── Table ── */}
      {loading ? (
        <p>Loading…</p>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table className="table" style={{ width: '100%', fontSize: '0.875rem' }}>
            <thead>
              <tr>
                <th style={{ width: 90 }}>Code</th>
                <th style={{ width: 70 }}>District</th>
                <th style={{ width: 70 }}>Unit</th>
                <th>Unit Name</th>
                <th style={{ minWidth: 220 }}>Site</th>
                <th style={{ width: 170 }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr><td colSpan={6} className="table-empty">No departments found.</td></tr>
              )}
              {rows.map(row => {
                const isEditing   = editId === row.id;
                const isSaving    = savingId === row.id;
                const isDeleting  = deletingId === row.id;
                const isAssigning = assigningId === row.id;

                return (
                  <tr key={row.id} style={{ background: isEditing ? 'var(--input-bg, #f9f9f9)' : undefined }}>
                    {/* Code */}
                    <td style={{ fontFamily: 'monospace', whiteSpace: 'nowrap' }}>
                      {isEditing
                        ? `${String(editForm.district || '').padStart(2, '0')}-${String(editForm.unit || '').padStart(4, '0')}`
                        : row.code}
                    </td>

                    {/* District */}
                    <td>
                      {isEditing
                        ? <input className="input" style={{ width: 60 }} value={editForm.district} onChange={setEF('district')} />
                        : row.district}
                    </td>

                    {/* Unit */}
                    <td>
                      {isEditing
                        ? <input className="input" style={{ width: 60 }} value={editForm.unit} onChange={setEF('unit')} />
                        : row.unit}
                    </td>

                    {/* Unit Name */}
                    <td>
                      {isEditing
                        ? <input className="input" style={{ width: '100%', minWidth: 180 }} value={editForm.unit_name} onChange={setEF('unit_name')} />
                        : row.unit_name}
                    </td>

                    {/* Site assignment */}
                    <td>
                      {isAssigning ? (
                        <div className="flex-row gap-sm align-center">
                          <SiteSelector
                            autoFocus
                            value={null}
                            onChange={(siteId) => {
                              if (siteId) handleSiteSelect(row.id, { id: siteId });
                              setAssigningId(null);
                            }}
                            variant="searchable"
                            placeholder="Search site..."
                            style={{ minWidth: 220 }}
                          />
                          <button className="btn btn-secondary" onClick={() => setAssigningId(null)}>Cancel</button>
                        </div>
                      ) : row.site_id ? (
                        <span className="flex-row gap-sm align-center" style={{ flexWrap: 'nowrap' }}>
                          <Link to={`/site/${row.site_id}`} style={{ fontSize: '0.85rem' }}>
                            {row.site_name || `Site ${row.site_id}`}
                          </Link>
                          {canEdit && (
                          <button
                            className="btn btn-secondary"
                            style={{ padding: '1px 6px', fontSize: '0.75rem' }}
                            title="Change site"
                            onClick={() => { setAssigningId(row.id); setEditId(null); }}
                          >✎</button>
                          )}
                          {canEdit && (
                          <button
                            className="btn btn-danger"
                            style={{ padding: '1px 6px', fontSize: '0.75rem' }}
                            title="Unassign site"
                            onClick={() => handleClearSite(row.id)}
                          >×</button>
                          )}
                        </span>
                      ) : (
                        canEdit ? (
                        <button
                          className="btn btn-secondary"
                          style={{ padding: '2px 8px', fontSize: '0.8rem' }}
                          onClick={() => { setAssigningId(row.id); setEditId(null); }}
                        >Assign Site</button>
                        ) : null
                      )}
                    </td>

                    {/* Actions */}
                    <td>
                      <span className="flex-row gap-sm">
                        {isEditing ? (
                          <>
                            <button className="btn" disabled={isSaving} onClick={() => saveEdit(row.id)}>
                              {isSaving ? '…' : 'Save'}
                            </button>
                            <button className="btn btn-secondary" onClick={cancelEdit}>Cancel</button>
                          </>
                        ) : canEdit ? (
                          <>
                            <button className="btn btn-secondary" onClick={() => startEdit(row)}>Edit</button>
                            <button
                              className="btn btn-danger"
                              disabled={isDeleting}
                              onClick={() => handleDelete(row.id)}
                            >{isDeleting ? '…' : 'Delete'}</button>
                          </>
                        ) : null}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Bottom pagination */}
      {!loading && rows.length > 0 && (
        <div className="flex-row gap-sm align-center" style={{ marginTop: 10 }}>
          <button className="btn btn-secondary" disabled={page <= 1}       onClick={() => goToPage(1)}>First</button>
          <button className="btn btn-secondary" disabled={page <= 1}       onClick={() => goToPage(page - 1)}>Prev</button>
          <span style={{ fontSize: '0.85rem', color: '#666' }}>Page {page} / {totalPages}</span>
          <button className="btn btn-secondary" disabled={page >= totalPages} onClick={() => goToPage(page + 1)}>Next</button>
          <button className="btn btn-secondary" disabled={page >= totalPages} onClick={() => goToPage(totalPages)}>Last</button>
        </div>
      )}
    </div>
  );
};

export default DepartmentsManager;
