import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.phase9 import cleanup_manifest, provision
from app.phase9_audit import audit


@pytest.fixture
def phase9_workspace():
    with TemporaryDirectory(prefix='stayops-phase9-test-') as directory:
        yield Path(directory)


def test_phase9_provisioning_and_rerun_use_isolated_database(setup, phase9_workspace, monkeypatch):
    client, factory, sent, *_ = setup
    monkeypatch.setattr(get_settings(), 'property_image_directory', str(phase9_workspace / 'media'))
    credentials = phase9_workspace / 'private' / 'credentials.json'
    with factory() as db:
        db.execute(text("UPDATE users SET is_active=false WHERE role_id='OWNER'"))
        db.commit()
        assert cleanup_manifest(db)['prop-sunrise'] == 'archive'
        first = provision(db, credentials, archive_obsolete=True)
        assert first['inserted'] and sum(first['distribution'].values()) == 17
        original = credentials.read_bytes()
        assert not provision(db, credentials, archive_obsolete=True)['inserted']
        assert credentials.read_bytes() == original
        count = lambda query: db.scalar(text(query))
        assert count("SELECT count(*) FROM rooms WHERE id LIKE 'phase9-%'") == 240
        assert count("SELECT count(*) FROM beds WHERE id LIKE 'phase9-%'") == 600
        assert 420 <= count("SELECT count(*) FROM tenant_occupancies WHERE property_id LIKE 'phase9-%'") <= 510
        assert count("SELECT count(*) FROM finance_payment_orders") == 0
        assert count("SELECT count(DISTINCT billing_period) FROM finance_invoices") == 12
        assert count("SELECT count(*) FROM (SELECT i.id FROM finance_invoices i JOIN finance_payments p ON p.invoice_id=i.id GROUP BY i.id HAVING sum(p.amount)>max(i.total)) AS overpaid") == 0
        assert count("SELECT count(*) FROM properties WHERE id='prop-sunrise' AND status='ARCHIVED'") == 1
        result = audit(db)
        assert not any(result['violations'].values()), result['violations']
        assert result['counts']['task_statuses']['PENDING'] > 0
        assert result['counts']['invoice_statuses']['ISSUED'] > 0
        db.rollback()
    accounts = json.loads(original)
    assert len(accounts) == len({item['password'] for item in accounts}) == 10
    for account in accounts:
        response = client.post('/api/v1/auth/login', json={k: account[k] for k in ('email', 'password')})
        assert response.status_code == 200, response.text
        assert response.json()['role'] == account['role']
        assert client.post('/api/v1/auth/logout').status_code == 200
    assert not sent
