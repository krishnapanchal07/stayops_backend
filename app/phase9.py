"""Explicit, repeatable Phase 9 provisioning for local demonstration databases."""

import json
import os
from collections import Counter
from pathlib import Path
from random import Random
from secrets import token_urlsafe

from sqlalchemy import func, select, text

from app.core.security import now, password_hasher
from app.db.session import get_session_factory
from app.modules.auth.models import Role, User
from app.modules.auth.schemas import validate_password
from app.modules.auth.seed import seed_roles
from app.modules.finance.business_date import business_today
from app.modules.properties.models import Property
from app.modules.properties.storage import storage
from app.modules.tenants.models import Occupancy
from app.phase9_backup import backup_and_verify, development_url, snapshot
from app.phase9_catalog import PROPERTIES
from app.phase9_data import (
    EMAIL_SUFFIX, PREFIX, REPRESENTATIVES, account_id, create_complaints, create_finance,
    create_inquiries, create_inventory, create_staff, create_tenants,
)
from app.phase9_media import import_media

ROOT = Path(__file__).resolve().parents[1]
LEGACY_CATALOG = ROOT / 'alembic' / 'versions' / '0004_property_catalog.json'
PUBLIC_FIXTURES = {'DEMO Cedar Courtyard PG', 'DEMO Willow Shared Hostel', 'DEMO Amber Co-living'}
PRIVATE_DIR = (
    Path(os.environ['LOCALAPPDATA']) / 'StayOps' / 'Phase9'
    if os.name == 'nt' and 'LOCALAPPDATA' in os.environ
    else Path.home() / '.local' / 'share' / 'stayops' / 'phase9'
)


def cleanup_manifest(db):
    legacy = {item['id']: item for item in json.loads(LEGACY_CATALOG.read_text(encoding='utf-8'))}
    result = {}
    for prop in db.scalars(select(Property).where(~Property.id.startswith(PREFIX)).order_by(Property.id)):
        original = legacy.get(prop.id)
        old_fixture = original and prop.name == original['name'] and prop.address == original['address']
        public_fixture = prop.name in PUBLIC_FIXTURES and prop.address == 'DEMO address — fictional development accommodation'
        verified = prop.is_demo and (old_fixture or public_fixture)
        occupied = db.scalar(select(func.count()).select_from(Occupancy).where(Occupancy.property_id == prop.id))
        result[prop.id] = 'archive' if verified and not occupied and prop.status != 'ARCHIVED' else (
            'already archived' if verified and prop.status == 'ARCHIVED' else 'preserve')
    return result


def write_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as file:
        json.dump(data, file, indent=2)
        file.flush()
        os.fsync(file.fileno())


def credentials_for(db, path):
    addresses = {f'{handle}{EMAIL_SUFFIX}' for handle, _, _ in REPRESENTATIVES}
    if path.is_file():
        saved = json.loads(path.read_text(encoding='utf-8'))
        if {item['email'] for item in saved} != addresses:
            raise RuntimeError('Existing private file does not identify the expected demonstration accounts.')
        return saved
    if db.scalar(select(User.id).where(User.email.in_(addresses)).limit(1)):
        raise RuntimeError('Existing demonstration credentials are unavailable. Account passwords were preserved.')
    saved = [dict(email=f'{handle}{EMAIL_SUFFIX}', name=name, role=role,
                  password=validate_password('So9!' + token_urlsafe(22)))
             for handle, name, role in REPRESENTATIVES]
    write_private(path, saved)
    return saved


def provision(db, private_path, *, archive_obsolete=False):
    """Seed atomically. Recorded image writes are removed if the transaction fails."""
    db.execute(text('SELECT pg_advisory_xact_lock(934001119)'))
    cleanup = cleanup_manifest(db)
    existing = db.scalar(select(func.count()).select_from(Property).where(Property.seed_key.startswith(PREFIX)))
    if existing:
        if existing != len(PROPERTIES):
            raise RuntimeError('Unexpected Phase 9 property count. Inspect the database before another seed.')
        saved = credentials_for(db, private_path)
        for item in saved:
            user = db.scalar(select(User).where(User.email == item['email']))
            if not (user and user.role_id == item['role'] and password_hasher.verify(item['password'], user.password_hash)):
                raise RuntimeError('Stored credential no longer matches the account. Passwords were preserved.')
        return {'inserted': False, 'cleanup': cleanup, 'archived': 0}

    saved = credentials_for(db, private_path)
    if not db.scalar(select(Role.id).limit(1)):
        seed_roles(db)
    existing_owner = db.scalar(select(User.id).where(User.role_id=='OWNER', User.is_active.is_(True)).limit(1))
    if existing_owner:
        raise RuntimeError('An existing owner needs explicit selection before Phase 9 can use that account.')
    users = {}
    for (handle, _, _), data in zip(REPRESENTATIVES, saved, strict=True):
        if data['email'] != f'{handle}{EMAIL_SUFFIX}':
            raise RuntimeError('Representative credential order does not match the seed catalog.')
        user = User(id=account_id(handle), email=data['email'], full_name=data['name'], role_id=data['role'],
                    password_hash=password_hasher.hash(data['password']), is_active=True, password_setup_pending=False)
        users[handle] = user
        db.add(user)
    db.flush()
    random = Random(9026)
    today = business_today()
    written = []
    try:
        properties, rooms, beds = create_inventory(db, users['jayesh.patel'], random)
        technician = create_staff(db, properties, users, password_hasher.hash(token_urlsafe(36)), today)
        admin = users['admin']
        tenants = create_tenants(db, properties, beds, users, today, random, admin)
        create_inquiries(db, properties, tenants, today, admin)
        create_finance(db, properties, tenants, admin, today)
        complaints = create_complaints(db, properties, tenants, technician, admin, today)
        media = import_media(db, properties, rooms, complaints, written)
        archived = []
        if archive_obsolete:
            for key, disposition in cleanup.items():
                if disposition == 'archive':
                    prop = db.get(Property, key)
                    prop.status, prop.is_public, prop.archived_at = 'ARCHIVED', False, now()
                    archived.append(key)
        db.commit()
    except Exception:
        db.rollback()
        for key in written:
            storage.delete(key)
        raise
    return {'inserted': True, 'cleanup': cleanup, 'archived': len(archived), 'archived_ids': archived,
            'distribution': dict(Counter(p.city for p in properties)), 'media_associations': media,
            'storage_bytes':sum(storage.path(key).stat().st_size for key in written)}


def verify_logins(private_path):
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app

    results = []
    settings = get_settings()
    saved = json.loads(private_path.read_text(encoding='utf-8'))
    from app.modules.tenants.models import Tenant

    with get_session_factory()() as db:
        dhruv_id = db.scalar(select(Tenant.id).where(Tenant.user_id == account_id('dhruv.patel')))
    for account in saved:
        with TestClient(create_app(), base_url='http://localhost',
                        headers={'Origin': settings.frontend_url, 'X-StayOps-CSRF':'1'}) as client:
            login = client.post('/api/v1/auth/login', json={key: account[key] for key in ('email', 'password')})
            login.raise_for_status()
            headers = {'Authorization':'Bearer ' + login.json()['access_token']}
            try:
                me = client.get('/api/v1/auth/me', headers=headers)
                me.raise_for_status()
                if me.json()['role'] != account['role'] or me.json()['user']['email'] != account['email']:
                    raise RuntimeError('Representative identity verification failed.')
                scope = verify_scope(client, account, headers, dhruv_id)
            finally:
                client.post('/api/v1/auth/logout', headers=headers).raise_for_status()
            results.append({'email':account['email'], 'role':account['role'], 'login_and_logout':'passed', 'scope':scope})
    return results


def verify_scope(client, account, headers, dhruv_id):
    def get(path):
        response = client.get('/api/v1' + path, headers=headers)
        response.raise_for_status()
        return response.json()

    handle = account['email'].split('@', 1)[0]
    role = account['role']
    if role == 'TENANT':
        expected_city, status = {
            'dhruv.patel': ('Ahmedabad', 'PAID'), 'riya.shah': ('Gandhinagar', 'PARTIALLY_PAID'),
            'harsh.prajapati': ('Patan', 'ISSUED'),
        }[handle]
        profile = get('/tenants/me')
        invoices = get('/finance/invoices?limit=50')['items']
        latest = max(invoices, key=lambda item: item['billingPeriod'])
        if profile['address']['city'] != expected_city or latest['status'] != status:
            raise RuntimeError('Representative tenant scenario does not match the seeded data.')
        if handle == 'dhruv.patel':
            payment = get('/finance/payments?limit=1')['items'][0]
            get(f"/finance/payments/{payment['id']}/receipt")
        else:
            denied = client.get(f'/api/v1/finance/tenants/{dhruv_id}/summary', headers=headers)
            if denied.status_code not in {403, 404}:
                raise RuntimeError('A tenant can access another representative tenant summary.')
        if handle == 'riya.shah':
            complaint = get('/complaints?limit=1')['items'][0]
            detail = get(f"/complaints/{complaint['id']}")
            attachment = detail['attachments'][0]
            route = f"/api/v1/complaints/{complaint['id']}/attachments/{attachment['id']}"
            response = client.get(route, headers=headers)
            response.raise_for_status()
            if response.headers['content-type'] != 'image/webp' or client.get(route).status_code != 401:
                raise RuntimeError('Private attachment delivery or access protection failed.')
        return f'{expected_city} tenant, current invoice {status}'

    properties = get('/properties?limit=100')['items']
    all_seeded = [prop for prop in properties if prop['id'].startswith(PREFIX)]
    scoped_cities = {'darshan.patel':'Ahmedabad', 'hetal.shah':'Gandhinagar', 'ramesh.solanki':'Mehsana', 'sanjay.parmar':'Rajkot'}
    if handle in scoped_cities:
        city = scoped_cities[handle]
        if {p['city'] for p in properties} != {city}:
            raise RuntimeError('Representative property scope does not match the expected city.')
        if role == 'WARDEN':
            other = 'phase9-p-05' if city == 'Ahmedabad' else 'phase9-p-01'
            if client.get('/api/v1/properties/' + other, headers=headers).status_code not in {403, 404}:
                raise RuntimeError('A warden can access another city’s property.')
        if role == 'MAINTENANCE' and not get('/maintenance/tasks?limit=1')['items']:
            raise RuntimeError('The maintenance account has no assigned tasks.')
        return f'{city}, {len(properties)} properties'
    if len(all_seeded) != len(PROPERTIES):
        raise RuntimeError('A representative administrator, owner or accountant cannot see the seeded portfolio.')
    if role in {'ACCOUNTANT', 'SUPER_ADMIN'}:
        get('/finance/overview')
    return f'{len(all_seeded)} seeded properties'


def run(args):
    development_url(args.database)
    if args.backup:
        print(json.dumps(backup_and_verify(args.database), indent=2))
        return
    private_path = PRIVATE_DIR / f'{args.database}-credentials.json'
    if args.verify_logins:
        print(json.dumps(verify_logins(private_path), indent=2))
        return
    if args.audit:
        from app.phase9_audit import audit
        with get_session_factory()() as db:
            result = audit(db)
        print(json.dumps(result, indent=2))
        if any(result['violations'].values()):
            raise SystemExit('Phase 9 data audit failed.')
        return
    with get_session_factory()() as db:
        before = snapshot(db.connection())
        if not args.apply:
            print(json.dumps(dict(before, database=args.database, cleanup=cleanup_manifest(db), mode='dry-run'), indent=2))
            return
        if not args.backup_report:
            raise SystemExit('--apply requires --backup-report from the verified backup.')
        if os.name == 'nt' and not PRIVATE_DIR.is_dir():
            raise SystemExit(f'Create a private Windows ACL-protected directory at {PRIVATE_DIR} before applying.')
        report = json.loads(args.backup_report.read_text(encoding='utf-8'))
        dump = Path(report['dump']).resolve()
        if not (report['database'] == args.database and report['revision'] == before['revision'] and
                report['restore_verified'] is True and dump.is_relative_to((ROOT/'backups').resolve()) and dump.is_file()):
            raise SystemExit('The verified backup does not match the selected database and revision.')
        outcome = provision(db, private_path, archive_obsolete=args.archive_obsolete)
        after = snapshot(db.connection())
    if outcome['inserted']:
        report_path = ROOT / 'backups' / f'phase9-{args.database}-manifest.json'
        report_path.write_text(json.dumps(dict(outcome, before=before, after=after), indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in outcome.items() if k not in {'media_associations', 'cleanup'}}, indent=2))
    print(json.dumps({'counts':after['counts'], 'credentials_file':str(private_path)}, indent=2))
