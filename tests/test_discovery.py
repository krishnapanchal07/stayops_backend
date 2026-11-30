from conftest import authorization, sign_in
from sqlalchemy import update

from app.modules.inventory.models import Room


def test_public_discovery_filters_on_saved_policy_and_room_amenities(setup):
    client, factory, *_ = setup
    headers = authorization(sign_in(client, 'admin@example.com'))
    property_id = 'prop-sunrise'
    property_url = f'/api/v1/properties/{property_id}'
    saved = client.get(property_url, headers=headers).json()
    fields = ('name', 'type', 'address', 'city', 'state', 'postalCode', 'isDemo', 'isPublic')
    payload = {field: saved[field] for field in fields}
    payload.update(genderPolicy='unisex', amenities=['Water Purifier'])
    response = client.patch(property_url, json=payload, headers=headers)
    assert response.status_code == 200
    assert response.json()['genderPolicy'] == 'unisex'

    with factory.begin() as db:
        db.execute(update(Room).where(Room.id == 'room-sunrise-205').values(amenities=['Storage Shelf']))
        db.execute(update(Room).where(Room.id == 'room-sunrise-302').values(amenities=['Desert Cooler']))

    def search(**filters):
        response = client.get('/api/v1/public/discovery', params={'propertyId': property_id, **filters})
        assert response.status_code == 200
        return response.json()

    result = search(gender='unisex', amenity=['storage shelf', 'Water Purifier'])
    assert result['total'] == 1
    assert result['properties'][0]['genderPolicy'] == 'unisex'
    assert {room['id'] for room in result['rooms']} == {'room-sunrise-205'}
    assert search(gender='female')['total'] == 0
    assert search(amenity=['Storage Shelf', 'Desert Cooler'])['total'] == 0
    assert search(amenity='Storage%Shelf')['total'] == 0

    payload.pop('genderPolicy')
    assert client.patch(property_url, json=payload, headers=headers).json()['genderPolicy'] == 'unisex'
    payload['genderPolicy'] = None
    assert client.patch(property_url, json=payload, headers=headers).json()['genderPolicy'] is None
    assert search(gender='unisex')['total'] == 0
    assert search()['total'] == 1
