"""
Tests for the Site Prioritization Model (Phase 1).
"""
import json
import pytest
from app.models import (
    Site, Service, UtilityBill, Equipment, EquipmentUsage,
    EquipmentCatalog, EquipmentCategory, Charger, Project,
    ProjectStep, ProjectStatus, SitePriorityWeight, SitePriorityScore,
)
from app.extensions import db
from app.services.priority_service import _gather_raw_values


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def seed_default_weights(db_session):
    """Ensure the Default weight profile exists."""
    profile = SitePriorityWeight(
        name='Default',
        vehicle_count_w=0.20,
        annual_miles_w=0.15,
        electrical_headroom_w=0.15,
        charger_gap_w=0.20,
        project_readiness_w=0.10,
        energy_demand_w=0.10,
        data_completeness_w=0.10,
    )
    db_session.add(profile)
    db_session.commit()
    return profile


@pytest.fixture
def populated_sites(db_session, seed_default_weights):
    """Create two sites: one fully documented, one with vehicles but no service."""
    cat = EquipmentCategory(code='PV', description='Passenger Vehicle', energy_per_mile=0.3)
    db_session.add(cat)
    db_session.flush()

    mc = EquipmentCatalog(mc_code='1234', description='Sedan', status='Active', equipment_category_code='PV')
    db_session.add(mc)
    db_session.flush()

    # Site A: fully documented
    site_a = Site(name='Site A', latitude=34.0, longitude=-118.0, address='1 Main St', city='LA')
    db_session.add(site_a)
    db_session.flush()

    svc = Service(site_id=site_a.id, utility='PGE', meter_number='M1',
                  main_breaker_amps=200, voltage=480, phase_count=3, power_factor=0.95)
    db_session.add(svc)
    db_session.flush()

    bill = UtilityBill(service_id=svc.id, year=2025, month=6, energy_usage=5000, max_power=50)
    db_session.add(bill)

    for i in range(10):
        eq = Equipment(site_id=site_a.id, equipment_id=100 + i, mc_code='1234', annual_miles=10000)
        db_session.add(eq)
    db_session.flush()

    charger = Charger(site_id=site_a.id, kw=7.2, port_count=4)
    db_session.add(charger)

    # Site B: vehicles but no service data
    site_b = Site(name='Site B', latitude=35.0, longitude=-119.0, address='2 Elm St', city='SF')
    db_session.add(site_b)
    db_session.flush()

    for i in range(50):
        eq = Equipment(site_id=site_b.id, equipment_id=200 + i, mc_code='1234', annual_miles=8000)
        db_session.add(eq)

    db_session.commit()
    return site_a, site_b


# ── Weight profile tests ──────────────────────────────────────────────

class TestWeightProfiles:

    def test_list_weights(self, client, seed_default_weights):
        res = client.get('/api/priorities/weights')
        assert res.status_code == 200
        data = json.loads(res.data)
        assert len(data) >= 1
        assert data[0]['name'] == 'Default'

    def test_create_weight_profile(self, client, seed_default_weights):
        res = client.post('/api/priorities/weights',
                          data=json.dumps({'name': 'Budget', 'vehicle_count_w': 0.30}),
                          content_type='application/json')
        assert res.status_code == 201
        data = json.loads(res.data)
        assert data['name'] == 'Budget'
        assert data['vehicle_count_w'] == 0.30

    def test_update_weight_profile(self, client, seed_default_weights):
        res = client.put(f'/api/priorities/weights/{seed_default_weights.id}',
                         data=json.dumps({'charger_gap_w': 0.30}),
                         content_type='application/json')
        assert res.status_code == 200
        assert json.loads(res.data)['charger_gap_w'] == 0.30

    def test_delete_default_fails(self, client, seed_default_weights):
        res = client.delete(f'/api/priorities/weights/{seed_default_weights.id}')
        assert res.status_code == 400

    def test_delete_custom_profile(self, client, seed_default_weights):
        create_res = client.post('/api/priorities/weights',
                                 data=json.dumps({'name': 'Custom'}),
                                 content_type='application/json')
        profile_id = json.loads(create_res.data)['id']
        res = client.delete(f'/api/priorities/weights/{profile_id}')
        assert res.status_code == 200


# ── Score calculation tests ───────────────────────────────────────────

class TestPriorityScores:

    def test_headroom_uses_three_phase_capacity_and_sums_service_peaks(
        self, db_session, populated_sites
    ):
        site_a, _ = populated_sites
        second_service = Service(
            site_id=site_a.id,
            utility='PGE',
            meter_number='M2',
            main_breaker_amps=100,
            voltage=480,
            phase_count=3,
            power_factor=0.95,
        )
        db_session.add(second_service)
        db_session.flush()
        db_session.add(UtilityBill(
            service_id=second_service.id,
            year=2025,
            month=6,
            energy_usage=2500,
            max_power=30,
        ))
        db_session.commit()

        values = _gather_raw_values()[site_a.id]
        total_capacity = (480 * 200 * 3 ** 0.5 * 0.95 + 480 * 100 * 3 ** 0.5 * 0.95) / 1000
        expected_headroom = (total_capacity - 50 - 30) / total_capacity
        assert values['headroom_ratio'] == pytest.approx(expected_headroom)

    def test_usage_mileage_fallback_uses_latest_trailing_12_months(
        self, db_session, populated_sites
    ):
        site_a, _ = populated_sites
        equipment = Equipment(site_id=site_a.id, mc_code='1234')
        db_session.add(equipment)
        db_session.flush()
        db_session.add_all([
            EquipmentUsage(equipment_id=equipment.id, year=2024, month=5, miles=100),
            EquipmentUsage(equipment_id=equipment.id, year=2024, month=7, miles=200),
            EquipmentUsage(equipment_id=equipment.id, year=2025, month=6, miles=300),
            EquipmentUsage(equipment_id=equipment.id, year=2025, month=7, miles=400),
        ])
        db_session.commit()

        values = _gather_raw_values()
        assert values[site_a.id]['annual_miles'] == pytest.approx(100700)

    def test_recalculate(self, client, populated_sites):
        res = client.post('/api/priorities/recalculate',
                          data=json.dumps({}),
                          content_type='application/json')
        assert res.status_code == 200
        data = json.loads(res.data)
        assert data['recalculated'] == 2  # two sites

    def test_scores_deterministic(self, client, populated_sites):
        """Same data + same weights = same scores."""
        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res1 = json.loads(client.get('/api/priorities/scores').data)

        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res2 = json.loads(client.get('/api/priorities/scores').data)

        scores1 = {s['site_id']: s['composite_score'] for s in res1['items']}
        scores2 = {s['site_id']: s['composite_score'] for s in res2['items']}
        assert scores1 == scores2

    def test_ranked_list(self, client, populated_sites):
        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res = client.get('/api/priorities/scores')
        assert res.status_code == 200
        data = json.loads(res.data)
        assert 'items' in data
        assert 'total' in data
        assert len(data['items']) == 2
        # Scores should be between 0 and 100
        for item in data['items']:
            assert 0 <= item['composite_score'] <= 100

    def test_site_b_needs_survey(self, client, populated_sites):
        """Site B has 50 vehicles but no service data → needs_survey = true."""
        site_a, site_b = populated_sites
        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res = client.get(f'/api/priorities/scores/{site_b.id}')
        assert res.status_code == 200
        data = json.loads(res.data)
        assert data['needs_survey'] is True
        assert data['data_completeness_score'] == 0

    def test_site_a_does_not_need_survey(self, client, populated_sites):
        site_a, site_b = populated_sites
        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res = client.get(f'/api/priorities/scores/{site_a.id}')
        data = json.loads(res.data)
        assert data['needs_survey'] is False
        assert data['data_completeness_score'] > 0

    def test_investigation_list(self, client, populated_sites):
        site_a, site_b = populated_sites
        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res = client.get('/api/priorities/investigation')
        assert res.status_code == 200
        data = json.loads(res.data)
        # Site B should appear; Site A should not
        site_ids = [s['site_id'] for s in data['items']]
        assert site_b.id in site_ids
        assert site_a.id not in site_ids

    def test_empty_site_scores_zero(self, client, db_session, seed_default_weights):
        """A site with no vehicles, no services, no projects scores 0."""
        empty = Site(name='Empty', latitude=0, longitude=0)
        db_session.add(empty)
        db_session.commit()

        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res = client.get(f'/api/priorities/scores/{empty.id}')
        data = json.loads(res.data)
        assert data['composite_score'] == 0
        assert data['investigation_urgency'] == 0

    def test_csv_export(self, client, populated_sites):
        client.post('/api/priorities/recalculate', data=json.dumps({}), content_type='application/json')
        res = client.get('/api/priorities/scores/export')
        assert res.status_code == 200
        assert 'text/csv' in res.content_type
