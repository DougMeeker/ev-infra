from flask import Blueprint, jsonify, request, current_app
from ..extensions import db
from ..models import Site, Equipment, EquipmentCatalog, Department
from ..services.utilization_service import import_utilization
import calendar
import csv
import os
import math
import sqlalchemy as sa
from sqlalchemy.orm import joinedload

fleet_bp = Blueprint("fleet", __name__)

FLEET_CSV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "FleetList.csv"))


def haversine(lat1, lon1, lat2, lon2):
    # Earth radius in km
    R = 6371.0
    dlat = math.radians((lat2 or 0) - (lat1 or 0))
    dlon = math.radians((lon2 or 0) - (lon1 or 0))
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1 or 0)) * math.cos(math.radians(lat2 or 0)) * math.sin(dlon/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def _site_has_department(site: Site, dept_id: str) -> bool:
    """Check if a site's department code matches, allowing padded or unpadded forms."""
    if not dept_id:
        return False

    value = str(dept_id).strip()
    if "-" in value:
        parts = value.split("-")
        if len(parts) != 2:
            return False
        district, unit = (part.strip() for part in parts)
        if not (district.isdigit() and unit.isdigit()):
            return False
    else:
        if not value.isdigit() or len(value) not in (5, 6):
            return False
        district, unit = value[:-4], value[-4:]

    if not (1 <= len(district) <= 2 and 1 <= len(unit) <= 4):
        return False
    department_code = (int(district), int(unit))

    for d in site.departments:
        if department_code == (d.district, d.unit):
            return True
    return False


def find_best_site(dept_name: str, district: str, lat: float, lon: float, dept_id: str = None, sites: list = None):
    if sites is None:
        sites = Site.query.filter_by(is_deleted=False).options(joinedload(Site.departments)).all()
    best = None
    confidence = 0.0

    # Rule 0: department code match via departments table
    if dept_id:
        for s in sites:
            if _site_has_department(s, dept_id):
                best = s
                confidence = 0.99
                break

    # Rule 1: use coordinates if present — nearest site within 10 km
    if best is None and lat is not None and lon is not None:
        nearest = None
        nearest_dist = None
        for s in sites:
            if s.latitude is None or s.longitude is None:
                continue
            d = haversine(lat, lon, s.latitude, s.longitude)
            if nearest_dist is None or d < nearest_dist:
                nearest = s
                nearest_dist = d
        if nearest is not None:
            best = nearest
            # Confidence based on proximity
            if nearest_dist is not None:
                if nearest_dist <= 2:
                    confidence = 0.95
                elif nearest_dist <= 5:
                    confidence = 0.8
                elif nearest_dist <= 10:
                    confidence = 0.6
                else:
                    confidence = 0.3

    # Rule 2: match by department/site name (case-insensitive contains)
    if best is None and dept_name:
        dn = dept_name.strip().lower()
        for s in sites:
            if not s.name:
                continue
            if dn in s.name.strip().lower():
                best = s
                confidence = max(confidence, 0.7)
                break

    # Rule 3: match district to city or name
    if best is None and district:
        dd = district.strip().lower()
        for s in sites:
            name = (s.name or "").strip().lower()
            city = (s.city or "").strip().lower()
            if dd and (dd == city or dd in name):
                best = s
                confidence = max(confidence, 0.6)
                break

    return best, confidence


def normalize_float(val):
    if val is None:
        return None
    try:
        s = str(val).strip().replace("'", "")
        if s == "":
            return None
        return float(s)
    except Exception:
        return None


def _errors_for_response(errors):
    all_errors = str(request.args.get('all_errors', 'false')).lower() in ('1', 'true', 'yes', 'y')
    return errors if all_errors else errors[:25]


# Normalization helpers to make CSV header handling more forgiving
def norm_header(h):
    if h is None:
        return None
    h = str(h).lstrip('\ufeff').strip()
    # Preserve case for simple alternates but lowercase for match groups
    return h


def norm_row_keys(row):
    return {norm_header(k): v for k, v in row.items()}


def getv(nrow, *keys):
    for k in keys:
        v = nrow.get(k)
        if v not in (None, ''):
            return v
    return None


def normalize_mc_code(mc: str):
    if mc is None:
        return None
    mc = str(mc).strip()
    if mc == "":
        return None
    # Strip leading zeros for matching
    stripped = mc.lstrip('0')
    return stripped if stripped != "" else "0"


def catalog_has_mc(mc: str):
    if not mc:
        return False
    # Try exact first, then leading-zero stripped variant
    entry = EquipmentCatalog.query.get(mc)
    if entry:
        return True
    alt = normalize_mc_code(mc)
    if alt and alt != mc:
        entry = EquipmentCatalog.query.get(alt)
        return bool(entry)
    return False


@fleet_bp.route("/match-preview", methods=["GET"])
def match_preview():
    if not os.path.exists(FLEET_CSV_PATH):
        return {"error": f"FleetList.csv not found at {FLEET_CSV_PATH}"}, 404
    previews = []
    # Optional confidence threshold
    try:
        min_conf = float(request.args.get('min_confidence', 0) or 0)
    except Exception:
        min_conf = 0.0
    with open(FLEET_CSV_PATH, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        raw_rows = [norm_row_keys(r) for r in reader]
        for row in raw_rows:
            raw_eq_id = (getv(row, 'Eq ID', 'EQ ID', 'eq id', 'equipment_id', 'equipment_identifier') or '').strip()
            try:
                eq_id = int(raw_eq_id) if raw_eq_id != '' else None
            except Exception:
                eq_id = None
            mc_code = (getv(row, 'MC', 'mc') or '').strip()
            dept_id = (getv(row, 'Dept ID', 'DEPT ID', 'dept id', 'department_id') or '').strip()
            dept_name = (getv(row, 'DEPT ID NAME', 'dept id name', 'department_name') or '').strip()
            district = (getv(row, 'District', 'district') or '').strip()
            lat = normalize_float(getv(row, 'CT_DEPT_LATITUDE', 'dept_latitude', 'latitude', 'lat'))
            lon = normalize_float(getv(row, 'CT_DEPT_LONGITUDE', 'dept_longitude', 'longitude', 'lon'))

            site, conf = find_best_site(dept_name, district, lat, lon, dept_id)
            if site and conf >= min_conf:
                catalog_exists = catalog_has_mc(mc_code)
                previews.append({
                    'equipment_id': eq_id,
                    'mc_code': mc_code,
                    'mc_known': catalog_exists,
                    'department_id': dept_id or None,
                    'department_name': dept_name or None,
                    'district': district or None,
                    'dept_lat': lat,
                    'dept_lon': lon,
                    'matched_site_id': site.id if site else None,
                    'matched_site_name': site.name if site else None,
                    'confidence': round(conf, 3)
                })
    return jsonify(previews), 200


@fleet_bp.route("/import", methods=["POST"])
def import_fleet():
    """Import FleetList.csv into Equipment table.
    Uses matching rules to assign site_id for each vehicle.
    If MC code not found in catalog, row is skipped and reported.
    Upserts by equipment_identifier within site: if same identifier exists, updates mc_code/department.
    """
    if not os.path.exists(FLEET_CSV_PATH):
        return {"error": f"FleetList.csv not found at {FLEET_CSV_PATH}"}, 404

    added = 0
    updated = 0
    skipped = 0
    errors = []

    # Optional confidence threshold
    try:
        min_conf = float(request.args.get('min_confidence', 0) or 0)
    except Exception:
        min_conf = 0.0

    with open(FLEET_CSV_PATH, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        raw_rows = [norm_row_keys(r) for r in reader]
        for idx, row in enumerate(raw_rows):
            try:
                raw_eq_id = (getv(row, 'Eq ID', 'EQ ID', 'eq id', 'equipment_id', 'equipment_identifier') or '').strip()
                try:
                    eq_id = int(raw_eq_id) if raw_eq_id != '' else None
                except Exception:
                    eq_id = None
                mc_code = (getv(row, 'MC', 'mc') or '').strip()
                dept_id = (getv(row, 'Dept ID', 'DEPT ID', 'dept id', 'department_id') or '').strip()
                dept_name = (getv(row, 'DEPT ID NAME', 'dept id name', 'department_name') or '').strip()
                district = (getv(row, 'District', 'district') or '').strip()
                lat = normalize_float(getv(row, 'CT_DEPT_LATITUDE', 'dept_latitude', 'latitude', 'lat'))
                lon = normalize_float(getv(row, 'CT_DEPT_LONGITUDE', 'dept_longitude', 'longitude', 'lon'))

                if eq_id is None:
                    skipped += 1
                    continue
                if not mc_code:
                    errors.append({'row': idx, 'error': 'Missing MC code', 'equipment_id': eq_id})
                    skipped += 1
                    continue

                # Resolve catalog entry allowing for leading zeros
                catalog = EquipmentCatalog.query.get(mc_code)
                if not catalog:
                    alt = normalize_mc_code(mc_code)
                    if alt and alt != mc_code:
                        catalog = EquipmentCatalog.query.get(alt)
                if not catalog:
                    errors.append({'row': idx, 'error': f'MC code {mc_code} not in catalog', 'equipment_id': eq_id})
                    skipped += 1
                    continue

                site, conf = find_best_site(dept_name, district, lat, lon, dept_id)
                if site is None or conf < min_conf:
                    errors.append({'row': idx, 'error': 'No site match above confidence threshold', 'department_name': dept_name, 'district': district, 'equipment_id': eq_id, 'confidence': round(conf, 3)})
                    skipped += 1
                    continue

                # Upsert globally by equipment_id to prevent duplicates across sites
                existing = Equipment.query.filter_by(equipment_id=eq_id).order_by(Equipment.id).first()
                # Use the catalog's canonical mc_code
                canonical_mc = catalog.mc_code if catalog else mc_code
                if existing:
                    # Move/align to matched site and update metadata
                    existing.site_id = site.id
                    existing.mc_code = canonical_mc
                    # Merge department_id tokens uniquely
                    if dept_id:
                        current = (existing.department_id or '').strip()
                        tokens = [t.strip() for t in current.split(',') if t.strip()]
                        if dept_id not in tokens:
                            tokens.append(dept_id)
                        existing.department_id = ','.join(tokens) if tokens else None
                    updated += 1
                else:
                    # Create new equipment entry
                    eq = Equipment(
                        site_id=site.id,
                        mc_code=canonical_mc,
                        equipment_id=eq_id,
                        department_id=(dept_id or None)
                    )
                    db.session.add(eq)
                    added += 1
            except Exception as e:
                errors.append({'row': idx, 'error': str(e)})
                skipped += 1

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return {"error": f"Failed to import fleet: {e}"}, 500

    return {
        'message': 'Fleet imported',
        'added': added,
        'updated': updated,
        'skipped': skipped,
        'errors': _errors_for_response(errors)
    }, 200


def _parse_four_header(header_row):
    """
    Parse the FOUR report header row into:
      - col: dict of uppercase-normalised name -> column index (for metadata)
      - month_groups: list of (yi, mi, di, mli, hi) index tuples for each period block
    """
    import re as _re
    norm_h = [_re.sub(r"\s+", " ", h.strip().upper()) for h in header_row]
    col = {name: i for i, name in enumerate(norm_h)}

    def _matches(a, b):
        return a == b or a.replace(" ", "") == b.replace(" ", "")

    metrics = ["GPS DAYS USED", "GPS MILES", "GPS ENG HRS"]
    groups = []
    for i in range(len(norm_h) - 4):
        if not all(_matches(norm_h[i + k + 2], metrics[k]) for k in range(3)):
            continue
        if _matches(norm_h[i], "YEAR") and _matches(norm_h[i + 1], "MONTH"):
            groups.append((i, i + 1, i + 2, i + 3, i + 4))
        elif _matches(norm_h[i], "MONTH") and _matches(norm_h[i + 1], "YEAR"):
            groups.append((i + 1, i, i + 2, i + 3, i + 4))
    return col, groups


_FOUR_MONTH_NUMBERS = {
    name.casefold(): month
    for month in range(1, 13)
    for name in (calendar.month_name[month], calendar.month_abbr[month])
}

def _four_month_number(value):
    numeric = _pf(value)
    if numeric is not None:
        if numeric.is_integer() and 1 <= numeric <= 12:
            return int(numeric)
        return None
    return _FOUR_MONTH_NUMBERS.get(str(value).strip().casefold())


def _pf(v):
    """Parse a CSV cell to float, returning None if blank/non-numeric."""
    s = str(v).strip() if v is not None else ""
    if not s or s.upper() in ("NA", "N/A"):
        return None
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def _four_usage_values(row):
    """Extract monthly usage tuples from numeric or month-name period cells."""
    values = []
    for i in range(len(row) - 4):
        year = _pf(row[i])
        month = _four_month_number(row[i + 1])
        if (
            year is None
            or not year.is_integer()
            or not 1900 <= year <= 2100
            or month is None
        ):
            month = _four_month_number(row[i])
            year = _pf(row[i + 1])
            if (
                month is None
                or year is None
                or not year.is_integer()
                or not 1900 <= year <= 2100
            ):
                continue

        days = _pf(row[i + 2])
        miles = _pf(row[i + 3])
        hours = _pf(row[i + 4])
        if days is not None or miles is not None or hours is not None:
            values.append((int(year), month, days, miles, hours))
    return values


@fleet_bp.route("/four/import", methods=["POST"])
def import_four_report():
    """Import a FOUR report CSV (e.g. JANUARY_2026_FOUR_REPORT.csv) into the Equipment table.

    Accepts multipart/form-data with field name 'file'.
    Processes EQID/DIST/DEPT ID/MC for equipment assignment and all 12 monthly
    GPS blocks (DAYS USED, MILES, ENG HRS) for usage upserts.

    Site assignment uses:
      Rule 0 — department code match via the departments table  (conf 0.99)
      Rule 3 — district number matches site name/city            (conf 0.60)

    Query params:
      - min_confidence: float, default 0.0
      - dry_run: 1/true/yes to preview without writing (default: false)
      - overwrite_dept: 1/true/yes to replace department_id with FOUR report value (default: false, appends)
      - all_errors: 1/true/yes to return all errors instead of the first 25 (default: false)
    """
    if 'file' not in request.files:
        return {"error": "No file provided (field 'file')"}, 400

    try:
        min_conf = float(request.args.get('min_confidence', 0) or 0)
    except Exception:
        min_conf = 0.0

    dry_run_raw = request.args.get('dry_run', 'false')
    dry_run = str(dry_run_raw).lower() in ('1', 'true', 'yes', 'y')
    overwrite_dept = str(request.args.get('overwrite_dept', 'false')).lower() in ('1', 'true', 'yes', 'y')

    import io
    file_storage = request.files['file']
    stream = io.StringIO(file_storage.stream.read().decode('utf-8-sig'), newline=None)

    added = 0
    updated = 0
    skipped = 0
    usage_upserted = 0
    errors = []
    preview = []

    # Pre-load all sites with departments once — avoids one DB round-trip per row
    all_sites = Site.query.filter_by(is_deleted=False).options(joinedload(Site.departments)).all()

    raw_reader = csv.reader(stream)
    try:
        header_row = next(raw_reader)
    except StopIteration:
        return {"error": "Empty file"}, 400

    col, header_groups = _parse_four_header(header_row)
    rows_list = list(raw_reader)
    total = len(rows_list)
    usage_rows = []  # (equipment_pk, year, month, days, miles, hours) collected for bulk upsert
    current_app.logger.info("[four/import] Starting: %d rows, dry_run=%s, sites loaded: %d, header_groups=%d", total, dry_run, len(all_sites), len(header_groups))
    for idx, raw_row in enumerate(rows_list):
        if idx > 0 and idx % 500 == 0:
            current_app.logger.info(
                "[four/import] Progress: %d/%d rows — added=%d updated=%d skipped=%d",
                idx, total, added, updated, skipped,
            )
        try:
            def _cell(name):
                i = col.get(name)
                return raw_row[i].strip() if i is not None and i < len(raw_row) else ''

            raw_eq_id = _cell('EQID')
            try:
                eq_id = int(raw_eq_id) if raw_eq_id else None
            except Exception:
                eq_id = None

            mc_code  = _cell('MC')
            dept_id  = _cell('DEPT ID')
            district = _cell('DIST')

            if eq_id is None:
                skipped += 1
                continue
            if not mc_code:
                errors.append({'row': idx, 'error': 'Missing MC code', 'equipment_id': eq_id})
                skipped += 1
                continue

            # Resolve catalog entry (allow leading zeros)
            catalog = EquipmentCatalog.query.get(mc_code)
            if not catalog:
                alt = normalize_mc_code(mc_code)
                if alt and alt != mc_code:
                    catalog = EquipmentCatalog.query.get(alt)
            if not catalog:
                errors.append({'row': idx, 'error': f'MC code {mc_code} not in catalog', 'equipment_id': eq_id})
                skipped += 1
                continue

            # FOUR report has no lat/lon or dept name — Rule 0 (dept code) then Rule 3 (district)
            site, conf = find_best_site('', district, None, None, dept_id, sites=all_sites)
            site_matched = site is not None and conf >= min_conf

            if not site_matched:
                errors.append({
                    'row': idx, 'error': 'No site match above confidence threshold',
                    'equipment_id': eq_id, 'dept_id': dept_id,
                    'district': district, 'confidence': round(conf or 0, 3)
                })

            canonical_mc = catalog.mc_code if catalog else mc_code

            if dry_run:
                entry = {
                    'equipment_id': eq_id,
                    'mc_code': canonical_mc,
                    'dept_id': dept_id or None,
                    'district': district or None,
                    'confidence': round(conf or 0, 3),
                }
                if site_matched:
                    entry['matched_site_id'] = site.id
                    entry['matched_site_name'] = site.name
                preview.append(entry)
                continue

            existing = Equipment.query.filter_by(equipment_id=eq_id).order_by(Equipment.id).first()
            if existing:
                # Always update department_id from FOUR report (authoritative)
                if dept_id:
                    if overwrite_dept:
                        existing.department_id = dept_id
                    else:
                        current = (existing.department_id or '').strip()
                        tokens = [t.strip() for t in current.split(',') if t.strip()]
                        if dept_id not in tokens:
                            tokens.append(dept_id)
                        existing.department_id = ','.join(tokens) if tokens else None
                # Only update site if confidence threshold met
                if site_matched:
                    existing.site_id = site.id
                    existing.mc_code = canonical_mc
                updated += 1
                eq_pk = existing.id
            else:
                if site_matched:
                    new_eq = Equipment(
                        site_id=site.id,
                        mc_code=canonical_mc,
                        equipment_id=eq_id,
                        department_id=(dept_id or None),
                    )
                    db.session.add(new_eq)
                    db.session.flush()  # populate new_eq.id
                    eq_pk = new_eq.id
                    added += 1
                else:
                    skipped += 1
                    continue
                    eq_pk = None

            # Collect usage rows for all month blocks
            if eq_pk is not None:
                usage_rows.extend(
                    (eq_pk, year, month, days, miles, hours)
                    for year, month, days, miles, hours in _four_usage_values(raw_row)
                )

        except Exception as e:
            errors.append({'row': idx, 'error': str(e)})
            skipped += 1

    current_app.logger.info(
        "[four/import] Done: %d rows total — added=%d updated=%d skipped=%d usage_rows=%d errors=%d dry_run=%s",
        total, added, updated, skipped, len(usage_rows), len(errors), dry_run,
    )

    if dry_run:
        return jsonify({
            'dry_run': True,
            'count': len(preview),
            'skipped': skipped,
            'header_groups_detected': len(header_groups),
            'errors': _errors_for_response(errors),
            'preview': preview,
        }), 200

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return {"error": f"Failed to import FOUR report: {e}"}, 500

    # Bulk upsert usage rows
    if usage_rows:
        try:
            upsert_sql = sa.text("""
                INSERT INTO equipment_usage (equipment_id, year, month, days_utilized, miles, driving_hours)
                VALUES (:eq_pk, :year, :month, :days, :miles, :hours)
                ON CONFLICT (equipment_id, year, month) DO UPDATE SET
                    days_utilized  = EXCLUDED.days_utilized,
                    miles          = EXCLUDED.miles,
                    driving_hours  = EXCLUDED.driving_hours,
                    updated_at     = CURRENT_TIMESTAMP
            """)
            for eq_pk, year, month, days, miles, hours in usage_rows:
                db.session.execute(upsert_sql, {
                    'eq_pk': eq_pk, 'year': year, 'month': month,
                    'days': days, 'miles': miles, 'hours': hours,
                })
            db.session.commit()
            usage_upserted = len(usage_rows)
        except Exception as e:
            db.session.rollback()
            current_app.logger.exception("[four/import] Usage upsert failed")
            return {
                'error': f'Equipment import completed, but usage upsert failed: {e}',
                'header_groups_detected': len(header_groups),
                'usage_rows_detected': len(usage_rows),
            }, 500

    return jsonify({
        'dry_run': False,
        'message': 'FOUR report imported',
        'added': added,
        'updated': updated,
        'skipped': skipped,
        'header_groups_detected': len(header_groups),
        'usage_rows_detected': len(usage_rows),
        'usage_upserted': usage_upserted,
        'errors': _errors_for_response(errors),
    }), 200


@fleet_bp.route("/usage/import", methods=["POST"])
def usage_import():
    """Import GPS Vehicle Utilization CSV (month inferred from filename).
    Accepts multipart/form-data with field name 'file'.
    """
    if 'file' not in request.files:
        return {"error": "No file provided (field 'file')"}, 400
    file_storage = request.files['file']
    return import_utilization(file_storage)


@fleet_bp.route("/telematics/mismatches", methods=["GET"])
def telematics_mismatches():
    """Return equipment/site mismatches based on telematics-inferred home site.

    Query params:
      - min_confidence: float, default 0.5
      - limit: int, default 500
      - refresh: bool/int, if truthy, refresh the materialized view first
    """
    # Params
    try:
        min_conf = float(request.args.get('min_confidence', 0.5) or 0.5)
    except Exception:
        min_conf = 0.5
    try:
        limit = int(request.args.get('limit', 500) or 500)
        if limit <= 0:
            limit = 500
    except Exception:
        limit = 500
    do_refresh = request.args.get('refresh')
    should_refresh = False
    if isinstance(do_refresh, str):
        should_refresh = do_refresh.lower() in ("1", "true", "yes", "y")
    elif isinstance(do_refresh, (int, bool)):
        should_refresh = bool(do_refresh)

    # Optionally refresh the MV (non-concurrent for simplicity and broad compatibility)
    if should_refresh:
        try:
            db.session.execute(sa.text("REFRESH MATERIALIZED VIEW public.fleet_telematics_site_inference"))
            db.session.commit()
        except Exception:
            db.session.rollback()

        sql = sa.text(
        """
        SELECT
          e.equipment_id,
          e.site_id AS assigned_site_id,
                    s1.name AS assigned_site_name,
                    s1.address AS assigned_site_address,
          i.vehicle_id,
          i.inferred_site_id,
                    s2.name AS inferred_site_name,
                    s2.address AS inferred_site_address,
          i.near_stops,
          i.confidence
        FROM public.fleet_telematics_site_inference i
        JOIN public.equipment e
          ON (i.vehicle_id ~ '^[0-9]+' AND e.equipment_id = i.vehicle_id::int)
        JOIN public.sites s1 ON s1.id = e.site_id
        LEFT JOIN public.sites s2 ON s2.id = i.inferred_site_id
        WHERE i.confidence >= :min_conf
          AND (e.site_id IS DISTINCT FROM i.inferred_site_id)
        ORDER BY i.confidence DESC
        LIMIT :lim
        """
    )
    rows = db.session.execute(sql, {"min_conf": min_conf, "lim": limit}).mappings().all()
    results = [dict(r) for r in rows]
    # Round confidence for presentation
    for r in results:
        try:
            r["confidence"] = round(float(r.get("confidence")), 3)
        except Exception:
            pass
    return jsonify(results), 200


@fleet_bp.route("/telematics/reassign", methods=["POST"])
def telematics_reassign():
    """Move high-confidence vehicles to the inferred site.

    Body or query params:
      - min_confidence: float, default 0.8
      - max_changes: int, default 200
      - dry_run: bool, default true (preview only)
      - refresh: bool, optional (if true, refresh MV before computing)

    Returns summary and (preview or applied) items.
    """
    # Parse params from query or JSON body
    payload = request.get_json(silent=True) or {}
    def pick(name, default=None):
        return payload.get(name, request.args.get(name, default))
    def to_float(v, d):
        try:
            return float(v)
        except Exception:
            return d
    def to_int(v, d):
        try:
            v = int(v)
            return v if v > 0 else d
        except Exception:
            return d
    def to_bool(v, d):
        if v is None:
            return d
        if isinstance(v, bool):
            return v
        s = str(v).lower()
        return s in ("1", "true", "yes", "y")

    min_conf = to_float(pick('min_confidence', 0.8), 0.8)
    max_changes = to_int(pick('max_changes', 200), 200)
    dry_run = to_bool(pick('dry_run', True), True)
    refresh = to_bool(pick('refresh', False), False)

    # Optionally refresh MV
    if refresh:
        try:
            db.session.execute(sa.text("REFRESH MATERIALIZED VIEW public.fleet_telematics_site_inference"))
            db.session.commit()
        except Exception:
            db.session.rollback()

    # Build candidates using MV
    candidates_sql = sa.text(
        """
        WITH candidates AS (
          SELECT
            e.id AS equipment_pk,
            e.equipment_id,
            e.site_id AS assigned_site_id,
            s1.name AS assigned_site_name,
            s1.address AS assigned_site_address,
            i.inferred_site_id,
            s2.name AS inferred_site_name,
            s2.address AS inferred_site_address,
            i.confidence
          FROM public.fleet_telematics_site_inference i
          JOIN public.equipment e
            ON (i.vehicle_id ~ '^[0-9]+' AND e.equipment_id = i.vehicle_id::int)
          JOIN public.sites s1 ON s1.id = e.site_id
          LEFT JOIN public.sites s2 ON s2.id = i.inferred_site_id
          WHERE i.confidence >= :min_conf
            AND i.inferred_site_id IS NOT NULL
            AND (e.site_id IS DISTINCT FROM i.inferred_site_id)
          ORDER BY i.confidence DESC
          LIMIT :lim
        )
        SELECT * FROM candidates
        """
    )
    c_rows = db.session.execute(candidates_sql, {"min_conf": min_conf, "lim": max_changes}).mappings().all()
    preview = [dict(r) for r in c_rows]
    for r in preview:
        try:
            r["confidence"] = round(float(r.get("confidence")), 3)
        except Exception:
            pass

    if dry_run or not preview:
        return jsonify({
            "dry_run": True,
            "min_confidence": min_conf,
            "max_changes": max_changes,
            "count": len(preview),
            "items": preview
        }), 200

    # Apply updates via CTE update
    update_sql = sa.text(
        """
        WITH candidates AS (
          SELECT
            e.id AS equipment_pk,
            e.equipment_id,
            e.site_id AS old_site_id,
            i.inferred_site_id,
            i.confidence,
            i.vehicle_id
          FROM public.fleet_telematics_site_inference i
          JOIN public.equipment e
            ON (i.vehicle_id ~ '^[0-9]+' AND e.equipment_id = i.vehicle_id::int)
          WHERE i.confidence >= :min_conf
            AND i.inferred_site_id IS NOT NULL
            AND (e.site_id IS DISTINCT FROM i.inferred_site_id)
          ORDER BY i.confidence DESC
          LIMIT :lim
        )
        UPDATE public.equipment e
        SET site_id = c.inferred_site_id
        FROM candidates c
        WHERE e.id = c.equipment_pk
        RETURNING e.id AS equipment_pk, e.equipment_id, c.vehicle_id, c.old_site_id, e.site_id AS new_site_id, c.confidence
        """
    )
    try:
        updated = db.session.execute(update_sql, {"min_conf": min_conf, "lim": max_changes}).mappings().all()
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Failed to apply updates: {str(e)}"}), 500

    # Insert audit records
    actor = payload.get('actor') or request.args.get('actor') or 'system'
    insert_sql = sa.text(
        """
        INSERT INTO public.equipment_site_reassign_audit
          (equipment_id, vehicle_id, old_site_id, new_site_id, confidence, actor)
        VALUES
          (:equipment_id, :vehicle_id, :old_site_id, :new_site_id, :confidence, :actor)
        """
    )
    inserted = 0
    for row in updated:
        params = {
            "equipment_id": row.get("equipment_id"),
            "vehicle_id": row.get("vehicle_id"),
            "old_site_id": row.get("old_site_id"),
            "new_site_id": row.get("new_site_id"),
            "confidence": row.get("confidence"),
            "actor": actor,
        }
        try:
            db.session.execute(insert_sql, params)
            inserted += 1
        except Exception:
            pass
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()

    return jsonify({
        "dry_run": False,
        "min_confidence": min_conf,
        "max_changes": max_changes,
        "applied_count": len(updated),
        "audit_inserted": inserted,
        "preview_count": len(preview),
        "applied_items": [dict(r) for r in updated]
    }), 200


@fleet_bp.route("/telematics/reassign/audit", methods=["GET"])
def telematics_reassign_audit():
    """List audit history for equipment site reassignments.

    Query params:
      - start: ISO date/time (inclusive)
      - end: ISO date/time (inclusive)
      - actor: filter by actor
      - equipment_id: int
      - old_site_id: int
      - new_site_id: int
      - limit: int (default 200)
      - page: int (default 1)
    """
    def to_int(v, d):
        try:
            vv = int(v)
            return vv if vv >= 0 else d
        except Exception:
            return d
    limit = to_int(request.args.get("limit"), 200)
    page = to_int(request.args.get("page"), 1)
    if limit <= 0:
        limit = 200
    if page <= 0:
        page = 1
    offset = (page - 1) * limit

    start = request.args.get("start")
    end = request.args.get("end")
    actor = request.args.get("actor")
    equipment_id = request.args.get("equipment_id")
    old_site_id = request.args.get("old_site_id")
    new_site_id = request.args.get("new_site_id")

    where = ["1=1"]
    params = {"lim": limit, "off": offset}
    if start:
        where.append("a.performed_at >= :start")
        params["start"] = start
    if end:
        where.append("a.performed_at <= :end")
        params["end"] = end
    if actor:
        where.append("a.actor = :actor")
        params["actor"] = actor
    if equipment_id:
        where.append("a.equipment_id = :equipment_id")
        params["equipment_id"] = equipment_id
    if old_site_id:
        where.append("a.old_site_id = :old_site_id")
        params["old_site_id"] = old_site_id
    if new_site_id:
        where.append("a.new_site_id = :new_site_id")
        params["new_site_id"] = new_site_id

    sql = sa.text(
        f"""
        SELECT
          a.id,
          a.equipment_id,
          a.vehicle_id,
          a.old_site_id,
          s1.name AS old_site_name,
          a.new_site_id,
          s2.name AS new_site_name,
          a.confidence,
          a.actor,
          a.performed_at
        FROM public.equipment_site_reassign_audit a
        LEFT JOIN public.sites s1 ON s1.id = a.old_site_id
        LEFT JOIN public.sites s2 ON s2.id = a.new_site_id
        WHERE {' AND '.join(where)}
        ORDER BY a.performed_at DESC
        LIMIT :lim OFFSET :off
        """
    )
    rows = db.session.execute(sql, params).mappings().all()
    items = [dict(r) for r in rows]
    # Round confidence for presentation
    for it in items:
        try:
            it["confidence"] = round(float(it.get("confidence")), 3)
        except Exception:
            pass
    return jsonify({
        "limit": limit,
        "page": page,
        "count": len(items),
        "items": items,
    }), 200


@fleet_bp.route("/telematics/mismatches/live", methods=["GET"])
def telematics_mismatches_live():
        """Compute mismatches on the fly with tunable lookback and distance.

        Query params:
            - lookback_days: int, default 180
            - max_km: float, default 5.0 (snap threshold)
            - min_confidence: float, default 0.5
            - limit: int, default 500
        """
        # Params
        def _to_int(v, d):
                try:
                        return int(v)
                except Exception:
                        return d
        def _to_float(v, d):
                try:
                        return float(v)
                except Exception:
                        return d
        lookback_days = _to_int(request.args.get('lookback_days'), 180)
        max_km = _to_float(request.args.get('max_km'), 5.0)
        min_conf = _to_float(request.args.get('min_confidence'), 0.5)
        limit = _to_int(request.args.get('limit'), 500)
        if limit <= 0:
                limit = 500

        sql = sa.text(
                """
                WITH recent AS (
                    SELECT
                        f.*,
                        COALESCE(
                            f.stop_point_lat,
                            NULLIF(TRIM(SPLIT_PART(f.stop_point_zone_center_latlon, ',', 1)), '')::double precision
                        ) AS stop_lat,
                        COALESCE(
                            f.stop_point_lng,
                            NULLIF(TRIM(SPLIT_PART(f.stop_point_zone_center_latlon, ',', 2)), '')::double precision
                        ) AS stop_lng
                    FROM public.fleet_daily_metrics f
                    WHERE f.activity_ts >= NOW() - (:lookback_days || ' days')::interval
                ),
                filtered AS (
                    SELECT * FROM recent WHERE stop_lat IS NOT NULL AND stop_lng IS NOT NULL
                ),
                nearest_site_per_stop AS (
                    SELECT
                        r.vehicle_id,
                        r.activity_ts::date AS activity_date,
                        s_near.site_id,
                        s_near.site_name,
                        s_near.dist_km
                    FROM filtered r
                    CROSS JOIN LATERAL (
                        SELECT
                            s.id AS site_id,
                            s.name AS site_name,
                            6371 * 2 * ASIN(
                                SQRT(
                                    POWER(SIN(RADIANS((s.latitude - r.stop_lat) / 2)), 2)
                                    + COS(RADIANS(r.stop_lat)) * COS(RADIANS(s.latitude))
                                    * POWER(SIN(RADIANS((s.longitude - r.stop_lng) / 2)), 2)
                                )
                            ) AS dist_km
                        FROM public.sites s
                        WHERE s.latitude IS NOT NULL AND s.longitude IS NOT NULL
                        ORDER BY dist_km
                        LIMIT 1
                    ) AS s_near
                ),
                near_snaps AS (
                    SELECT n.*
                    FROM nearest_site_per_stop n
                    WHERE n.dist_km <= :max_km
                ),
                site_freq AS (
                    SELECT
                        vehicle_id,
                        site_id,
                        MIN(site_name) AS site_name,
                        COUNT(*) AS near_stops,
                        COUNT(*)::numeric / NULLIF(SUM(COUNT(*)) OVER (PARTITION BY vehicle_id), 0) AS freq
                    FROM near_snaps
                    GROUP BY vehicle_id, site_id
                ),
                inferred_site AS (
                    SELECT DISTINCT ON (vehicle_id)
                        vehicle_id,
                        site_id AS inferred_site_id,
                        site_name AS inferred_site_name,
                        near_stops,
                        freq AS confidence
                    FROM site_freq
                    ORDER BY vehicle_id, near_stops DESC, site_id
                )
                SELECT
                    e.equipment_id,
                    e.site_id AS assigned_site_id,
                    s1.name AS assigned_site_name,
                    s1.address AS assigned_site_address,
                    i.vehicle_id,
                    i.inferred_site_id,
                    s2.name AS inferred_site_name,
                    s2.address AS inferred_site_address,
                    i.near_stops,
                    i.confidence
                FROM inferred_site i
                JOIN public.equipment e
                    ON (i.vehicle_id ~ '^[0-9]+' AND e.equipment_id = i.vehicle_id::int)
                JOIN public.sites s1 ON s1.id = e.site_id
                LEFT JOIN public.sites s2 ON s2.id = i.inferred_site_id
                WHERE i.confidence >= :min_conf
                    AND (e.site_id IS DISTINCT FROM i.inferred_site_id)
                ORDER BY i.confidence DESC
                LIMIT :lim
                """
        )
        rows = db.session.execute(sql, {
                "lookback_days": lookback_days,
                "max_km": max_km,
                "min_conf": min_conf,
                "lim": limit
        }).mappings().all()
        results = [dict(r) for r in rows]
        for r in results:
                try:
                        r["confidence"] = round(float(r.get("confidence")), 3)
                except Exception:
                        pass
        return jsonify(results), 200
