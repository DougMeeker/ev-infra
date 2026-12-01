"""
Tests for the Peak Concurrent kWh calculation in site_equipment_energy.

Peak Concurrent kWh = sum of each vehicle's item_daily_max_kwh, where
item_daily_max_kwh = max over all months of (month_miles * energy_per_mile / days_utilized).

This metric represents the conservative worst-case daily energy demand if every vehicle
at a site hit its peak-month daily energy on the same day.
"""
import pytest
from app.extensions import db
from app.models import (
    Site, Equipment, EquipmentUsage, EquipmentCatalog, EquipmentCategory,
)
from app.services.equipment_service import site_equipment_energy


# ── Helpers ──────────────────────────────────────────────────────────

def _make_category(session, code, energy_per_mile, miles_per_kwh=None):
    cat = EquipmentCategory(
        code=code,
        description=f"Test category {code}",
        energy_per_mile=energy_per_mile,
        miles_per_kwh=miles_per_kwh,
    )
    session.add(cat)
    session.flush()
    return cat


def _make_catalog(session, mc_code, category_code):
    cat = EquipmentCatalog(
        mc_code=mc_code,
        description=f"Catalog {mc_code}",
        equipment_category_code=category_code,
    )
    session.add(cat)
    session.flush()
    return cat


def _make_equipment(session, site_id, mc_code, **kwargs):
    eq = Equipment(site_id=site_id, mc_code=mc_code, **kwargs)
    session.add(eq)
    session.flush()
    return eq


def _make_usage(session, equipment_id, year, month, miles, days_utilized, driving_hours=None):
    u = EquipmentUsage(
        equipment_id=equipment_id,
        year=year,
        month=month,
        miles=miles,
        days_utilized=days_utilized,
        driving_hours=driving_hours,
    )
    session.add(u)
    session.flush()
    return u


# ── Fixtures ─────────────────────────────────────────────────────────

@pytest.fixture
def site(db_session):
    s = Site(name="Peak kWh Test Site", latitude=0, longitude=0)
    db_session.add(s)
    db_session.commit()
    return s


@pytest.fixture
def category_pv(db_session):
    """Passenger vehicle category: 0.3 kWh/mile."""
    return _make_category(db_session, "PV", energy_per_mile=0.3)


@pytest.fixture
def category_hd(db_session):
    """Heavy-duty category: 2.0 kWh/mile."""
    return _make_category(db_session, "HD", energy_per_mile=2.0)


@pytest.fixture
def category_inv(db_session):
    """Category using miles_per_kwh instead of energy_per_mile (inverse)."""
    return _make_category(db_session, "INV", energy_per_mile=None, miles_per_kwh=4.0)


@pytest.fixture
def catalog_pv(db_session, category_pv):
    return _make_catalog(db_session, "PV001", "PV")


@pytest.fixture
def catalog_hd(db_session, category_hd):
    return _make_catalog(db_session, "HD001", "HD")


@pytest.fixture
def catalog_inv(db_session, category_inv):
    return _make_catalog(db_session, "INV01", "INV")


# ── Tests ────────────────────────────────────────────────────────────

class TestPeakConcurrentKwh:
    """Tests for site_peak_concurrent_kwh within site_equipment_energy."""

    def test_single_vehicle_single_month(self, db_session, site, catalog_pv):
        """One vehicle, one month → peak concurrent = that month's daily energy."""
        eq = _make_equipment(db_session, site.id, "PV001")
        _make_usage(db_session, eq.id, 2026, 1, miles=600, days_utilized=20)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200

        # item_daily_max = 600 * 0.3 / 20 = 9.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(9.0, abs=0.01)

    def test_single_vehicle_multiple_months_picks_max(self, db_session, site, catalog_pv):
        """Multiple months → peak concurrent uses the highest daily energy month."""
        eq = _make_equipment(db_session, site.id, "PV001")
        # Month with lower daily: 300 mi * 0.3 / 20 = 4.5 kWh/day
        _make_usage(db_session, eq.id, 2025, 6, miles=300, days_utilized=20)
        # Month with higher daily: 500 mi * 0.3 / 10 = 15.0 kWh/day
        _make_usage(db_session, eq.id, 2025, 7, miles=500, days_utilized=10)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        assert result['site_peak_concurrent_kwh'] == pytest.approx(15.0, abs=0.01)

    def test_multiple_vehicles_sums_individual_peaks(self, db_session, site, catalog_pv, catalog_hd):
        """Two vehicles → peak concurrent = sum of each vehicle's peak daily energy."""
        eq1 = _make_equipment(db_session, site.id, "PV001")
        eq2 = _make_equipment(db_session, site.id, "HD001")
        # PV: 600 mi * 0.3 / 20 = 9.0
        _make_usage(db_session, eq1.id, 2026, 1, miles=600, days_utilized=20)
        # HD: 200 mi * 2.0 / 10 = 40.0
        _make_usage(db_session, eq2.id, 2026, 1, miles=200, days_utilized=10)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # 9.0 + 40.0 = 49.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(49.0, abs=0.01)

    def test_multiple_vehicles_each_picks_own_peak(self, db_session, site, catalog_pv, catalog_hd):
        """Each vehicle independently selects its own worst month."""
        eq1 = _make_equipment(db_session, site.id, "PV001")
        eq2 = _make_equipment(db_session, site.id, "HD001")
        # PV: month 3 = 900*0.3/15=18, month 4 = 300*0.3/20=4.5 → peak = 18
        _make_usage(db_session, eq1.id, 2025, 3, miles=900, days_utilized=15)
        _make_usage(db_session, eq1.id, 2025, 4, miles=300, days_utilized=20)
        # HD: month 3 = 100*2.0/10=20, month 4 = 400*2.0/8=100 → peak = 100
        _make_usage(db_session, eq2.id, 2025, 3, miles=100, days_utilized=10)
        _make_usage(db_session, eq2.id, 2025, 4, miles=400, days_utilized=8)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # 18.0 + 100.0 = 118.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(118.0, abs=0.01)

    def test_no_usage_returns_none(self, db_session, site, catalog_pv):
        """Vehicle with no usage → peak concurrent is None."""
        _make_equipment(db_session, site.id, "PV001")
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        assert result['site_peak_concurrent_kwh'] is None

    def test_zero_days_utilized_excluded(self, db_session, site, catalog_pv):
        """Months with days_utilized=0 are skipped in daily max calculation."""
        eq = _make_equipment(db_session, site.id, "PV001")
        _make_usage(db_session, eq.id, 2025, 5, miles=1000, days_utilized=0)
        _make_usage(db_session, eq.id, 2025, 6, miles=300, days_utilized=15)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # Only month 6 counts: 300 * 0.3 / 15 = 6.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(6.0, abs=0.01)

    def test_null_days_utilized_excluded(self, db_session, site, catalog_pv):
        """Months with days_utilized=None are skipped."""
        eq = _make_equipment(db_session, site.id, "PV001")
        _make_usage(db_session, eq.id, 2025, 5, miles=500, days_utilized=None)
        _make_usage(db_session, eq.id, 2025, 6, miles=200, days_utilized=10)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # 200 * 0.3 / 10 = 6.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(6.0, abs=0.01)

    def test_outside_trailing_window_excluded(self, db_session, site, catalog_pv):
        """Usage older than the 12-month window does not contribute."""
        eq = _make_equipment(db_session, site.id, "PV001")
        # This is 13 months before Jan 2026 (Dec 2024 is ordinal 24299, window starts Feb 2025 = 24301)
        _make_usage(db_session, eq.id, 2024, 12, miles=9999, days_utilized=10)
        # Inside window
        _make_usage(db_session, eq.id, 2025, 6, miles=100, days_utilized=10)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # Only month 2025-06: 100 * 0.3 / 10 = 3.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(3.0, abs=0.01)

    def test_no_energy_factor_excluded(self, db_session, site):
        """Vehicle whose catalog category has no energy factor → doesn't contribute."""
        cat = _make_category(db_session, "NONE", energy_per_mile=None, miles_per_kwh=None)
        _make_catalog(db_session, "NO001", "NONE")
        eq = _make_equipment(db_session, site.id, "NO001")
        _make_usage(db_session, eq.id, 2026, 1, miles=500, days_utilized=20)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        assert result['site_peak_concurrent_kwh'] is None

    def test_miles_per_kwh_inverse_used(self, db_session, site, catalog_inv):
        """Category with only miles_per_kwh → energy_per_mile = 1/miles_per_kwh."""
        eq = _make_equipment(db_session, site.id, "INV01")
        # energy_per_mile = 1/4.0 = 0.25
        # daily_max = 400 * 0.25 / 20 = 5.0
        _make_usage(db_session, eq.id, 2026, 1, miles=400, days_utilized=20)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        assert result['site_peak_concurrent_kwh'] == pytest.approx(5.0, abs=0.01)

    def test_mixed_vehicles_some_without_energy(self, db_session, site, catalog_pv):
        """Only vehicles with valid energy factors contribute to the sum."""
        cat = _make_category(db_session, "NE", energy_per_mile=None)
        _make_catalog(db_session, "NE001", "NE")

        eq1 = _make_equipment(db_session, site.id, "PV001")
        eq2 = _make_equipment(db_session, site.id, "NE001")
        _make_usage(db_session, eq1.id, 2026, 1, miles=600, days_utilized=20)
        _make_usage(db_session, eq2.id, 2026, 1, miles=600, days_utilized=20)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # Only PV contributes: 600 * 0.3 / 20 = 9.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(9.0, abs=0.01)

    def test_annual_miles_override_does_not_affect_daily_max(self, db_session, site, catalog_pv):
        """annual_miles override affects total energy but daily_max uses actual monthly usage."""
        eq = _make_equipment(db_session, site.id, "PV001", annual_miles=10000)
        _make_usage(db_session, eq.id, 2026, 1, miles=600, days_utilized=20)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # daily_max still from actual usage: 600 * 0.3 / 20 = 9.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(9.0, abs=0.01)
        # But total energy uses annual override
        assert result['total_energy_kwh'] == pytest.approx(10000 * 0.3, abs=0.1)

    def test_item_daily_max_exposed_per_vehicle(self, db_session, site, catalog_pv):
        """Each item in the response includes its own daily_max_kwh."""
        eq = _make_equipment(db_session, site.id, "PV001")
        _make_usage(db_session, eq.id, 2025, 11, miles=300, days_utilized=15)
        _make_usage(db_session, eq.id, 2025, 12, miles=500, days_utilized=10)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        items = result['items']
        assert len(items) == 1
        # max of 300*0.3/15=6.0 vs 500*0.3/10=15.0 → 15.0
        assert items[0]['daily_max_kwh'] == pytest.approx(15.0, abs=0.01)

    def test_cross_year_window(self, db_session, site, catalog_pv):
        """Window spanning two calendar years correctly includes both years."""
        eq = _make_equipment(db_session, site.id, "PV001")
        # Window for end_year=2026, end_month=6 → Jun 2025 – Jun 2026
        _make_usage(db_session, eq.id, 2025, 7, miles=200, days_utilized=10)   # in window
        _make_usage(db_session, eq.id, 2026, 3, miles=400, days_utilized=20)   # in window
        _make_usage(db_session, eq.id, 2025, 5, miles=9999, days_utilized=5)   # OUTSIDE (before Jun 2025)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 6)
        assert status == 200
        # 2025-07: 200*0.3/10=6.0; 2026-03: 400*0.3/20=6.0 → max=6.0
        assert result['site_peak_concurrent_kwh'] == pytest.approx(6.0, abs=0.01)

    def test_deleted_site_returns_404(self, db_session):
        """Deleted site → 404."""
        s = Site(name="Deleted", latitude=0, longitude=0, is_deleted=True)
        db_session.add(s)
        db_session.commit()

        result, status = site_equipment_energy(s.id, 2026, 1)
        assert status == 404

    def test_empty_site_returns_none(self, db_session, site):
        """Site with no equipment → peak concurrent is None."""
        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        assert result['site_peak_concurrent_kwh'] is None

    def test_period_label_format(self, db_session, site, catalog_pv):
        """Verify the period_label covers the trailing 12-month window."""
        eq = _make_equipment(db_session, site.id, "PV001")
        _make_usage(db_session, eq.id, 2026, 1, miles=100, days_utilized=10)
        db_session.commit()

        result, status = site_equipment_energy(site.id, 2026, 1)
        assert status == 200
        # Jan 2026 → window = Feb 2025 – Jan 2026
        assert result['period_label'] == "Feb 2025 \u2013 Jan 2026"

    def test_aggregate_metrics_exposes_sum_of_vehicle_peaks(
        self, client, db_session, site, catalog_pv
    ):
        """Aggregate metrics use the site's exact peak-concurrent calculation."""
        eq1 = _make_equipment(db_session, site.id, "PV001")
        eq2 = _make_equipment(db_session, site.id, "PV001")
        _make_usage(db_session, eq1.id, 2025, 12, miles=300, days_utilized=10)
        _make_usage(db_session, eq1.id, 2026, 1, miles=150, days_utilized=10)
        _make_usage(db_session, eq2.id, 2025, 11, miles=600, days_utilized=20)
        _make_usage(db_session, eq2.id, 2025, 12, miles=100, days_utilized=20)
        db_session.commit()

        response = client.get('/api/sites/metrics/aggregate?limit=100')
        assert response.status_code == 200
        rows = response.get_json()['data']
        site_row = next(row for row in rows if row['site_id'] == site.id)
        # Vehicle peaks are 9 kWh/day each; do not use the single-site daily maximum of 9.
        assert site_row['site_peak_concurrent_kwh'] == pytest.approx(18.0, abs=0.01)
