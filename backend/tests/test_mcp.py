"""
Tests for the MCP Knowledge Base Integration (Phase 2).
"""
import json
from unittest.mock import patch, MagicMock

import pytest
from app.models import (
    Site, Service, Equipment, EquipmentCatalog, EquipmentCategory,
    Charger, Project, ProjectStep, ProjectStatus, McpSyncLog,
    SitePriorityWeight, SitePriorityScore, Department,
)
from app.extensions import db


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def sample_site_with_data(db_session):
    """Create a site with service, equipment, and charger data."""
    site = Site(name='MCP Test Site', latitude=34.0, longitude=-118.0,
                address='100 MCP Ave', city='Sacramento')
    db_session.add(site)
    db_session.flush()

    dept = Department(district=4, unit=100, unit_name='Test Unit', site_id=site.id)
    db_session.add(dept)

    svc = Service(site_id=site.id, utility='PGE', meter_number='M100',
                  main_breaker_amps=400, voltage=480, phase_count=3, power_factor=0.95)
    db_session.add(svc)

    cat = EquipmentCategory(code='PV', description='Passenger Vehicle', energy_per_mile=0.3)
    db_session.add(cat)
    db_session.flush()

    mc = EquipmentCatalog(mc_code='9999', description='Test Vehicle',
                          status='Active', equipment_category_code='PV')
    db_session.add(mc)
    db_session.flush()

    eq = Equipment(site_id=site.id, mc_code='9999', annual_miles=12000)
    db_session.add(eq)

    ch = Charger(site_id=site.id, kw=7.2, port_count=1, handle_type='J1772')
    db_session.add(ch)

    db_session.commit()
    return site


@pytest.fixture
def sample_project_with_status(db_session, sample_site_with_data):
    """Create a project with steps and a status entry."""
    project = Project(name='MCP Test Project', description='Testing MCP sync')
    db_session.add(project)
    db_session.flush()

    project.sites.append(sample_site_with_data)

    step1 = ProjectStep(project_id=project.id, step_order=1, title='Planning')
    step2 = ProjectStep(project_id=project.id, step_order=2, title='Design')
    db_session.add_all([step1, step2])
    db_session.flush()

    status = ProjectStatus(project_id=project.id, site_id=sample_site_with_data.id,
                           current_step=1, status_message='Started planning')
    db_session.add(status)
    db_session.commit()
    return project


# ── Document generator tests ─────────────────────────────────────────

class TestDocumentGenerators:

    def test_site_summary_doc(self, db_session, sample_site_with_data):
        from app.services.mcp_sync_service import _site_summary_doc
        doc = _site_summary_doc(sample_site_with_data)
        assert doc['uri'] == f'evinfra://sites/{sample_site_with_data.id}'
        assert 'MCP Test Site' in doc['text']
        assert '480V' in doc['text']
        assert '1 vehicles assigned' in doc['text']
        assert 'Chargers installed: 1' in doc['text']

    def test_fleet_profile_doc(self, db_session, sample_site_with_data):
        from app.services.mcp_sync_service import _fleet_profile_doc
        doc = _fleet_profile_doc(sample_site_with_data)
        assert doc['uri'] == f'evinfra://sites/{sample_site_with_data.id}/fleet'
        assert 'Fleet at MCP Test Site: 1 vehicles' in doc['text']
        assert 'Passenger Vehicle' in doc['text']

    def test_project_status_doc(self, db_session, sample_project_with_status):
        from app.services.mcp_sync_service import _project_status_doc
        doc = _project_status_doc(sample_project_with_status)
        assert doc['uri'] == f'evinfra://projects/{sample_project_with_status.id}'
        assert 'MCP Test Project' in doc['text']
        assert '1 sites enrolled' in doc['text']
        assert 'Planning' in doc['text']

    def test_priority_scores_doc_empty(self, db_session):
        from app.services.mcp_sync_service import _priority_scores_doc
        doc = _priority_scores_doc()
        assert doc['uri'] == 'evinfra://priorities/latest'
        assert 'No priority scores' in doc['text']

    def test_priority_scores_doc_with_data(self, db_session, sample_site_with_data):
        from app.services.mcp_sync_service import _priority_scores_doc
        weight = SitePriorityWeight(name='Default', vehicle_count_w=0.2,
                                     annual_miles_w=0.15, electrical_headroom_w=0.15,
                                     charger_gap_w=0.2, project_readiness_w=0.1,
                                     energy_demand_w=0.1, data_completeness_w=0.1)
        db_session.add(weight)
        db_session.flush()

        score = SitePriorityScore(site_id=sample_site_with_data.id,
                                   weight_profile_id=weight.id,
                                   composite_score=75.5)
        db_session.add(score)
        db_session.commit()

        doc = _priority_scores_doc()
        assert 'profile: Default' in doc['text']
        assert 'MCP Test Site' in doc['text']


# ── Sync service tests (with mocked HTTP) ────────────────────────────

class TestSyncService:

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_sync_site_disabled(self, mock_post, mock_delete, app, db_session, sample_site_with_data):
        """Sync should be skipped when MCP_SYNC_ENABLED is False."""
        from app.services.mcp_sync_service import sync_site
        result = sync_site(sample_site_with_data.id)
        assert result.get('skipped') is True
        mock_post.assert_not_called()
        mock_delete.assert_not_called()

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_sync_site_enabled(self, mock_post, mock_delete, app, db_session, sample_site_with_data):
        """When enabled, sync_site should DELETE then POST for each of 2 docs."""
        app.config['MCP_SYNC_ENABLED'] = True
        mock_delete.return_value = MagicMock(status_code=200)
        mock_delete.return_value.raise_for_status = MagicMock()
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.raise_for_status = MagicMock()

        from app.services.mcp_sync_service import sync_site
        result = sync_site(sample_site_with_data.id)
        assert result.get('synced') == 2
        # One DELETE + one POST per document = 2 each
        assert mock_delete.call_count == 2
        assert mock_post.call_count == 2

        # Verify delete was called before post (no stale chunks)
        delete_order = mock_delete.call_args_list[0]
        assert f'evinfra://sites/{sample_site_with_data.id}' in str(delete_order)

        # Verify log was created
        log = McpSyncLog.query.order_by(McpSyncLog.id.desc()).first()
        assert log.sync_type == 'site'
        assert log.status == 'success'
        assert log.document_count == 2

        app.config['MCP_SYNC_ENABLED'] = False

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_sync_site_first_run_404_ignored(self, mock_post, mock_delete, app, db_session, sample_site_with_data):
        """A 404 on DELETE (first-ever sync) must be silently ignored."""
        app.config['MCP_SYNC_ENABLED'] = True
        not_found = MagicMock(status_code=404)
        not_found.raise_for_status = MagicMock()
        mock_delete.return_value = not_found
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.raise_for_status = MagicMock()

        from app.services.mcp_sync_service import sync_site
        result = sync_site(sample_site_with_data.id)
        # Should succeed even though DELETE returned 404
        assert result.get('synced') == 2

        app.config['MCP_SYNC_ENABLED'] = False

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_sync_project(self, mock_post, mock_delete, app, db_session, sample_project_with_status):
        """sync_project should DELETE then POST 1 doc."""
        app.config['MCP_SYNC_ENABLED'] = True
        mock_delete.return_value = MagicMock(status_code=200)
        mock_delete.return_value.raise_for_status = MagicMock()
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.raise_for_status = MagicMock()

        from app.services.mcp_sync_service import sync_project
        result = sync_project(sample_project_with_status.id)
        assert result.get('synced') == 1
        assert mock_delete.call_count == 1
        assert mock_post.call_count == 1

        app.config['MCP_SYNC_ENABLED'] = False

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_sync_all(self, mock_post, mock_delete, app, db_session, sample_project_with_status):
        """sync_all should bulk-DELETE evinfra:// prefix, then POST all docs."""
        app.config['MCP_SYNC_ENABLED'] = True
        mock_delete.return_value = MagicMock(status_code=200)
        mock_delete.return_value.raise_for_status = MagicMock()
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.raise_for_status = MagicMock()

        from app.services.mcp_sync_service import sync_all
        result = sync_all()
        # 1 site × 2 docs + 1 project doc + 1 priority doc = 4
        assert result.get('synced') == 4
        # 1 bulk-purge DELETE + 4 per-doc DELETEs = 5
        assert mock_delete.call_count == 5
        assert mock_post.call_count == 4

        # Verify the first delete was the bulk purge (uri_prefix param)
        first_delete_kwargs = mock_delete.call_args_list[0]
        assert 'evinfra://' in str(first_delete_kwargs)

        log = McpSyncLog.query.filter_by(sync_type='full').first()
        assert log.status == 'success'
        assert log.document_count == 4

        app.config['MCP_SYNC_ENABLED'] = False

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_sync_error_logged(self, mock_post, mock_delete, app, db_session, sample_site_with_data):
        """HTTP errors should be caught and logged, not raised."""
        app.config['MCP_SYNC_ENABLED'] = True
        mock_delete.side_effect = Exception('Connection refused')

        from app.services.mcp_sync_service import sync_site
        result = sync_site(sample_site_with_data.id)
        assert 'error' in result
        assert 'Connection refused' in result['error']

        log = McpSyncLog.query.order_by(McpSyncLog.id.desc()).first()
        assert log.status == 'error'
        assert 'Connection refused' in log.error_message

        app.config['MCP_SYNC_ENABLED'] = False

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_sync_idempotent(self, mock_post, mock_delete, app, db_session, sample_site_with_data):
        """Running sync_site twice must not accumulate stale chunks (§5.3.1.1).

        Each call issues DELETE before POST, so the second run cleans up the
        first run's data.  The service-level doc count should be 2 each time.
        """
        app.config['MCP_SYNC_ENABLED'] = True
        mock_delete.return_value = MagicMock(status_code=200)
        mock_delete.return_value.raise_for_status = MagicMock()
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.raise_for_status = MagicMock()

        from app.services.mcp_sync_service import sync_site
        result1 = sync_site(sample_site_with_data.id)
        result2 = sync_site(sample_site_with_data.id)

        assert result1.get('synced') == 2
        assert result2.get('synced') == 2
        # Each call: 2 DELETEs + 2 POSTs — totals double across both calls
        assert mock_delete.call_count == 4
        assert mock_post.call_count == 4

        app.config['MCP_SYNC_ENABLED'] = False


# ── Route tests ──────────────────────────────────────────────────────

class TestMcpRoutes:

    def test_status_endpoint(self, client, db_session):
        resp = client.get('/api/mcp/status')
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'enabled' in data
        assert 'last_sync' in data
        assert 'total_documents_synced' in data

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_full_sync_endpoint_disabled(self, mock_post, mock_delete, client, db_session):
        """Full sync endpoint should return skipped when disabled."""
        resp = client.post('/api/mcp/sync')
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get('skipped') is True

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_site_sync_endpoint(self, mock_post, mock_delete, client, db_session, sample_site_with_data):
        """Site sync endpoint should return skipped when disabled."""
        resp = client.post(f'/api/mcp/sync/site/{sample_site_with_data.id}')
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get('skipped') is True

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_project_sync_endpoint(self, mock_post, mock_delete, client, db_session, sample_project_with_status):
        """Project sync endpoint should return skipped when disabled."""
        resp = client.post(f'/api/mcp/sync/project/{sample_project_with_status.id}')
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get('skipped') is True

    @patch('app.services.mcp_sync_service.requests.delete')
    @patch('app.services.mcp_sync_service.requests.post')
    def test_full_sync_endpoint_enabled(self, mock_post, mock_delete, app, client, db_session, sample_project_with_status):
        """Full sync should DELETE all evinfra:// docs then ingest fresh ones."""
        app.config['MCP_SYNC_ENABLED'] = True
        mock_delete.return_value = MagicMock(status_code=200)
        mock_delete.return_value.raise_for_status = MagicMock()
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.raise_for_status = MagicMock()

        resp = client.post('/api/mcp/sync')
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get('synced') == 4

        app.config['MCP_SYNC_ENABLED'] = False
