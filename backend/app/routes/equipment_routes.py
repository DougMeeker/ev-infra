from datetime import datetime
from flask import request, jsonify, current_app
from sqlalchemy import func
from ..extensions import db
from ..models import Equipment, EquipmentUsage, Site
from .site_routes import site_bp
from ..auth import can_edit_site, can_edit_vehicle
from ..services.equipment_service import (
    list_equipment as svc_list_equipment,
    create_equipment as svc_create_equipment,
    get_equipment as svc_get_equipment,
    update_equipment as svc_update_equipment,
    delete_equipment as svc_delete_equipment,
    list_equipment_usage as svc_list_equipment_usage,
    upsert_equipment_usage as svc_upsert_equipment_usage,
    site_equipment_energy as svc_site_equipment_energy,
)


@site_bp.route("/<int:site_id>/equipment", methods=["GET"])
def list_equipment(site_id):
    year = request.args.get('year')
    month = request.args.get('month')
    try:
        if year and month:
            end_year = int(year)
            end_month = int(month)
        else:
            # Use latest available (year, month) for this site's equipment via ordinal
            latest_ordinal = db.session.query(
                func.max(EquipmentUsage.year * 12 + EquipmentUsage.month - 1)
            ).join(Equipment, Equipment.id == EquipmentUsage.equipment_id)\
                .filter(Equipment.site_id == site_id)\
                .scalar()
            if latest_ordinal is not None:
                end_year = latest_ordinal // 12
                end_month = (latest_ordinal % 12) + 1
            else:
                now = datetime.utcnow()
                end_year = now.year - 1
                end_month = 12
    except ValueError:
        now = datetime.utcnow()
        end_year = now.year - 1
        end_month = 12
    # Optional pagination
    def to_int(val, default=None):
        try:
            return int(val)
        except (TypeError, ValueError):
            return default
    page = to_int(request.args.get('page'), 1)
    per_page = to_int(request.args.get('per_page'), 25)
    if page is None or page <= 0:
        page = 1
    if per_page is None or per_page <= 0:
        per_page = 25
    sort_by = request.args.get('sort_by') or None
    sort_dir = request.args.get('sort_dir', 'asc')
    if sort_dir not in ('asc', 'desc'):
        sort_dir = 'asc'
    return svc_list_equipment(site_id, end_year, end_month, page=page, per_page=per_page, sort_by=sort_by, sort_dir=sort_dir)


@site_bp.route("/<int:site_id>/equipment", methods=["POST"])
def create_equipment(site_id):
    data = request.get_json() or {}
    result = svc_create_equipment(site_id, data)
    if isinstance(result, tuple) and result[1] == 201:
        try:
            from ..services.mcp_sync_service import sync_site
            sync_site(site_id)
        except Exception:
            pass
    return result


@site_bp.route("/equipment/<int:equipment_id>", methods=["GET"])
def get_equipment(equipment_id):
    return svc_get_equipment(equipment_id)


@site_bp.route("/equipment/<int:equipment_id>", methods=["PUT"])
def update_equipment(equipment_id):
    if current_app.config.get("OIDC_ENABLED") and not can_edit_vehicle(equipment_id):
        return jsonify({"error": "Insufficient permissions"}), 403
    data = request.get_json() or {}
    return svc_update_equipment(equipment_id, data)


@site_bp.route("/equipment/<int:equipment_id>/transfer", methods=["POST"])
def transfer_equipment(equipment_id):
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return jsonify({"error": "Equipment not found"}), 404

    data = request.get_json(silent=True) or {}
    try:
        destination_site_id = int(data.get("destination_site_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "destination_site_id must be a valid site ID"}), 400

    if destination_site_id == equipment.site_id:
        return jsonify({"error": "Equipment is already assigned to that site"}), 400

    destination = Site.query.get(destination_site_id)
    if not destination or destination.is_deleted:
        return jsonify({"error": "Destination site not found"}), 404

    if current_app.config.get("OIDC_ENABLED") and (
        not can_edit_site(equipment.site_id) or not can_edit_site(destination_site_id)
    ):
        return jsonify({
            "error": "You need edit access to both the source and destination sites to transfer equipment."
        }), 403

    return svc_update_equipment(equipment_id, {"site_id": destination_site_id})


@site_bp.route("/transfer-sites", methods=["GET"])
def list_transfer_sites():
    sites = Site.query.filter_by(is_deleted=False).order_by(Site.name.asc()).all()
    return jsonify([
        {
            "id": site.id,
            "name": site.name,
            "address": site.address,
            "city": site.city,
        }
        for site in sites
        if can_edit_site(site.id)
    ]), 200


@site_bp.route("/equipment/<int:equipment_id>", methods=["DELETE"])
def delete_equipment(equipment_id):
    if current_app.config.get("OIDC_ENABLED") and not can_edit_vehicle(equipment_id):
        return jsonify({"error": "Insufficient permissions"}), 403
    return svc_delete_equipment(equipment_id)


@site_bp.route("/equipment/<int:equipment_id>/usage", methods=["GET"])
def list_equipment_usage(equipment_id):
    return svc_list_equipment_usage(equipment_id)


@site_bp.route("/equipment/<int:equipment_id>/usage", methods=["POST"])
def upsert_equipment_usage(equipment_id):
    data = request.get_json() or {}
    return svc_upsert_equipment_usage(equipment_id, data)


@site_bp.route("/<int:site_id>/equipment/energy", methods=["GET"])
def site_equipment_energy(site_id):
    year_param = request.args.get('year')
    month_param = request.args.get('month')
    try:
        if year_param and month_param:
            end_year = int(year_param)
            end_month = int(month_param)
        else:
            latest_ordinal = db.session.query(
                func.max(EquipmentUsage.year * 12 + EquipmentUsage.month - 1)
            ).join(Equipment, Equipment.id == EquipmentUsage.equipment_id)\
                .filter(Equipment.site_id == site_id)\
                .scalar()
            if latest_ordinal is not None:
                end_year = latest_ordinal // 12
                end_month = (latest_ordinal % 12) + 1
            else:
                now = datetime.utcnow()
                end_year = now.year - 1
                end_month = 12
    except ValueError:
        now = datetime.utcnow()
        end_year = now.year - 1
        end_month = 12
    return svc_site_equipment_energy(site_id, end_year, end_month)
