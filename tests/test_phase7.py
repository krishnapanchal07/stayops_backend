from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import smtplib

from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.security import digest, now
from app.modules.auth import mail_budget
from app.modules.auth.models import AuthEmailAttempt, PasswordResetToken, User
from app.modules.properties.models import Property
from conftest import PASSWORD, authorization, sign_in

AUTH = '/api/v1/auth'
INQUIRIES = '/api/v1/inquiries'
APPLICANT = {'name': 'Example Applicant', 'email': 'phase7@example.com', 'phone': '+91 98765 43210',
    'gender': 'PREFER_NOT_TO_SAY', 'applicantType': 'STUDENT'}


def test_public_inquiry_validations_and_conversion(setup):
    client, factory, sent, *_ = setup
    with factory() as db:
        db.get(Property, 'prop-greenview').is_public = False
        db.commit()
        initial_users = db.scalar(select(func.count()).select_from(User))
    assert 'Ahmedabad' in client.get(INQUIRIES + '/options/locations').json()
    options = client.get(INQUIRIES + '/options/properties', params={'city': 'Ahmedabad'}).json()
    assert {'id': 'prop-sunrise', 'name': 'Sunrise PG'} in options
    assert not any(item['id'] == 'prop-greenview' for item in options)
    invalid_submissions = [
        {'phone': '1234567890'}, {'gender': 'INVALID'}, {'applicantType': 'TENANT'},
        {'applicantType': 'STAFF_APPLICANT', 'propertyId': 'prop-sunrise'},
        {'applicantType': 'OTHER', 'preferredCity': 'Ahmedabad'}, {'interestedJobRole': 'WARDEN'},
        {'preferredCity': 'Ahmedabad', 'propertyId': 'prop-greenview'}, {'preferredCity': 'Wrong City'},
        {'preferredMoveIn': '2000-01-01'}, {'role': 'SUPER_ADMIN'},
    ]
    for index, values in enumerate(invalid_submissions):
        payload = APPLICANT | {'email': f'invalid{index}@example.com'} | values
        assert client.post(INQUIRIES + '/general', json=payload).status_code == 422
    response = client.post(INQUIRIES + '/general', json=APPLICANT | {
        'preferredCity': 'Ahmedabad', 'propertyId': 'prop-sunrise', 'message': 'An ensuite room if available.'})
    assert response.status_code == 201
    item = response.json()
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(User)) == initial_users
    assert sent == []
    headers = authorization(sign_in(client, 'admin@example.com'))
    filtered = client.get(INQUIRIES, params={'query': '9876543210', 'preferredCity': 'Ahmedabad',
        'applicantType': 'STUDENT', 'propertyId': 'prop-sunrise'}, headers=headers).json()
    assert filtered['items'][0]['id'] == item['id']
    route = f"{INQUIRIES}/{item['id']}"
    for status in ('CONTACTED', 'SHORTLISTED', 'APPROVED'):
        assert client.patch(route + '/status', json={'status': status}, headers=headers).status_code == 200
    tenant = {'firstName': 'Example', 'lastName': 'Applicant', 'email': item['email'],
        'phone': item['phone'], 'gender': item['gender'], 'propertyId': item['propertyId']}
    assert client.post(route + '/convert', json={}, headers=headers).status_code == 422
    converted = client.post(route + '/convert', json={'tenant': tenant}, headers=headers)
    assert converted.status_code == 200
    assert converted.json()['tenant']['bedId'] is None
    assert converted.json()['tenant']['invitationStatus'] == 'SENT'
    assert len(sent) == 1
    assert client.post(route + '/convert', json={'tenant': tenant}, headers=headers).status_code == 409


def test_shared_budget_atomic_reservation_and_reset_limits(setup, monkeypatch):
    client, factory, sent, *_ = setup
    monkeypatch.setattr(get_settings(), 'smtp_daily_send_limit', 2)

    def reserve(index):
        with factory() as db:
            result = mail_budget.reserve(db, f'qa{index}@example.com', 'INVITATION')
            db.commit()
            return result

    with ThreadPoolExecutor(max_workers=5) as executor:
        reserved = list(executor.map(reserve, range(5)))
    assert sum(value is not None for value in reserved) == 2
    for _ in range(4):
        assert client.post(AUTH + '/forgot-password', json={'email': 'tenant@example.com'}).status_code == 202
    assert sent == []
    with factory() as db:
        db.execute(update(AuthEmailAttempt).values(created_at=now() - timedelta(hours=25)))
        db.commit()
    monkeypatch.setattr(get_settings(), 'smtp_daily_send_limit', 50)
    for _ in range(4):
        assert client.post(AUTH + '/forgot-password', json={'email': 'tenant@example.com'}).status_code == 202
    assert len(sent) == 3


def test_uncertain_setup_delivery_preserves_recovery(setup, monkeypatch):
    client, factory, sent, *_ = setup
    headers = authorization(sign_in(client, 'admin@example.com'))

    def uncertain(email, link):
        sent.append((email, link))
        raise smtplib.SMTPServerDisconnected('ambiguous delivery')

    monkeypatch.setattr('app.services.email_service.send_staff_setup_email', uncertain)
    payload = {'full_name': 'Pending User', 'role': 'OWNER', 'email': 'pending@example.com'}
    response = client.post(AUTH + '/users', json=payload, headers=headers)
    result = response.json()
    assert response.status_code == 201 and result['invitationStatus'] == 'UNCERTAIN'
    assert client.post(f"{AUTH}/users/{result['userId']}/resend-invite", headers=headers).json()['invitationStatus'] == 'RATE_LIMITED'
    assert client.post(AUTH + '/forgot-password', json={'email': payload['email']}).status_code == 202
    assert len(sent) == 1
    raw = sent[0][1].split('#token=')[1]
    with factory() as db:
        token = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_digest == digest(raw)))
        assert token.purpose == 'ACCOUNT_SETUP'
        account = db.get(User, token.user_id)
        account.is_active = False
        db.commit()
    change = {'token': raw, 'new_password': PASSWORD}
    assert client.post(AUTH + '/create-password', json=change).status_code == 400
    with factory() as db:
        assert db.get(User, token.user_id).password_setup_pending
