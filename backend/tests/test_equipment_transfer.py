from app.models import Equipment, EquipmentCatalog, EquipmentUsage, Site


def test_transfer_moves_equipment_and_preserves_usage(client, db_session, sample_site):
    destination = Site(name='Destination Site', latitude=35.0, longitude=-120.0)
    catalog = EquipmentCatalog(mc_code='TRK', description='Truck')
    db_session.add_all([destination, catalog])
    db_session.flush()

    equipment = Equipment(site_id=sample_site.id, equipment_id=1008, mc_code=catalog.mc_code)
    db_session.add(equipment)
    db_session.flush()
    usage = EquipmentUsage(equipment_id=equipment.id, year=2025, month=1, miles=100)
    db_session.add(usage)
    db_session.commit()

    response = client.post(
        f'/api/sites/equipment/{equipment.id}/transfer',
        json={'destination_site_id': destination.id},
    )

    assert response.status_code == 200
    assert response.get_json()['site_id'] == destination.id
    assert Equipment.query.get(equipment.id).site_id == destination.id
    assert EquipmentUsage.query.get(usage.id).equipment_id == equipment.id


def test_transfer_rejects_current_site(client, db_session, sample_site):
    catalog = EquipmentCatalog(mc_code='TRK', description='Truck')
    db_session.add(catalog)
    db_session.flush()
    equipment = Equipment(site_id=sample_site.id, mc_code=catalog.mc_code)
    db_session.add(equipment)
    db_session.commit()

    response = client.post(
        f'/api/sites/equipment/{equipment.id}/transfer',
        json={'destination_site_id': sample_site.id},
    )

    assert response.status_code == 400
    assert Equipment.query.get(equipment.id).site_id == sample_site.id


def test_transfer_sites_only_returns_sites_user_can_edit(client, db_session, sample_site, monkeypatch):
    destination = Site(name='Destination Site', latitude=35.0, longitude=-120.0)
    db_session.add(destination)
    db_session.commit()

    from app.routes import equipment_routes
    monkeypatch.setattr(equipment_routes, 'can_edit_site', lambda site_id: site_id == sample_site.id)

    response = client.get('/api/sites/transfer-sites')

    assert response.status_code == 200
    assert [site['id'] for site in response.get_json()] == [sample_site.id]
