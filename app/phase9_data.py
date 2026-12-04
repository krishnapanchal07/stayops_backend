"""Build the Phase 9 inventory, fictional people and operational history."""

from datetime import UTC, datetime, timedelta
from random import Random
from uuid import NAMESPACE_URL, uuid5

from app.core.security import digest
from app.modules.auth.models import PropertyAssignment, User
from app.modules.complaints.models import Complaint, Comment, Event, Task
from app.modules.finance.models import Expense, Invoice, InvoiceItem
from app.modules.finance.service import add_successful_payment
from app.modules.inquiries.models import Inquiry, InquiryStatusEvent
from app.modules.inventory.models import Bed, Building, Floor, Room
from app.modules.properties.models import Property
from app.modules.staff.models import StaffProfile
from app.modules.tenants.models import Occupancy, Tenant, TenantActivity
from app.phase9_catalog import PROPERTIES, person

PREFIX = 'phase9-'
EMAIL_SUFFIX = '@stayops.example.com'
REPRESENTATIVES = (
    ('admin', 'StayOps Demonstration Administrator', 'SUPER_ADMIN'),
    ('jayesh.patel', 'Jayesh Patel', 'OWNER'),
    ('darshan.patel', 'Darshan Patel', 'WARDEN'),
    ('hetal.shah', 'Hetal Shah', 'WARDEN'),
    ('mihir.desai', 'Mihir Desai', 'ACCOUNTANT'),
    ('ramesh.solanki', 'Ramesh Solanki', 'SECURITY'),
    ('sanjay.parmar', 'Sanjay Parmar', 'MAINTENANCE'),
    ('dhruv.patel', 'Dhruv Patel', 'TENANT'),
    ('riya.shah', 'Riya Shah', 'TENANT'),
    ('harsh.prajapati', 'Harsh Prajapati', 'TENANT'),
)


def seed_id(key):
    return uuid5(NAMESPACE_URL, 'stayops:phase9:v1:' + key)


def account_id(handle):
    return seed_id('account:' + handle)


def timestamp(day, hour=10):
    return datetime.combine(day, datetime.min.time(), UTC).replace(hour=hour)


def create_inventory(db, owner, random):
    properties, buildings, floors, rooms, beds = [], [], [], [], []
    rent_ranges = {1: (9000, 16000), 2: (6500, 11000), 3: (4500, 8000), 4: (3500, 6500)}
    for pi, (city, locality, pin, lat, lng, name, kind, policy, description) in enumerate(PROPERTIES):
        key = f'{PREFIX}p-{pi+1:02d}'
        amenities = ['Wi-Fi', 'Housekeeping', 'Water Purifier']
        amenities += ['Mess', 'Study Table'] if pi % 3 == 0 else ['Laundry', 'Hot Water']
        prop = Property(id=key, seed_key=key, name=name, type=kind, gender_policy=policy,
                        owner_user_id=owner.id, address=f'{name}, {locality}', city=city, locality=locality,
                        postal_code=pin, state='Gujarat', latitude=lat, longitude=lng,
                        email=f'residence-{pi+1:02d}{EMAIL_SUFFIX}', is_public=True, is_demo=True,
                        amenities=amenities, description=description + ' Quiet hours are 10 pm to 7 am. Smoking is prohibited in shared areas.')
        properties.append(prop)
        for bi in range(2 if pi < 7 else 1):
            building = Building(id=f'{key}-b{bi+1}', property_id=key, name=('Main Block', 'East Wing')[bi],
                                building_code=('MAIN', 'EAST')[bi], description='Residential block and shared access corridor.')
            buildings.append(building)
            for fi, floor_name in enumerate(('Ground Floor', 'First Floor', 'Second Floor')):
                floor = Floor(id=f'{building.id}-f{fi}', building_id=building.id, floor_number=fi, name=floor_name)
                floors.append(floor)
                for ri in range(1, 5 if len(floors) <= 24 else 4):
                    sequence = len(rooms)
                    capacity = (2, 3, 4, 1)[sequence % 4]
                    premium = capacity == 1 and sequence % 8 == 3
                    low, high = (12000, 20000) if premium else rent_ranges[capacity]
                    rent = min(high, low + random.randrange((high-low)//250 + 1) * 250)
                    room = Room(id=f'{floor.id}-r{ri}', floor_id=floor.id,
                                room_number=f'{fi}{ri:02d}' if fi else f'G{ri:02d}', room_type='PREMIUM' if premium else 'STANDARD',
                                sharing_type=f'{capacity}_SHARING', capacity=capacity, monthly_rent=rent, security_deposit=rent,
                                status='MAINTENANCE' if sequence % 37 == 30 else 'AVAILABLE',
                                amenities=['Wardrobe', 'Study Table', 'AC', 'Attached Bathroom'] if premium else ['Wardrobe', 'Fan', 'Study Table'],
                                description=f'Furnished {capacity}-person room with personal storage and a study area.')
                    rooms.append((prop, building, floor, room))
                    for bed_no in range(capacity):
                        letter = chr(65 + bed_no)
                        bed = Bed(id=f'{room.id}-{letter}', room_id=room.id, bed_number=letter, label=f'Bed {letter}', rent=rent,
                                  status='MAINTENANCE' if room.status == 'MAINTENANCE' else
                                  'RESERVED' if (sequence + 1) % 41 == 0 and bed_no == 0 else 'AVAILABLE')
                        beds.append((prop, building, floor, room, bed))

    for items in (properties, buildings, floors, [r[3] for r in rooms], [b[4] for b in beds]):
        db.add_all(items)
        db.flush()
    db.add_all(PropertyAssignment(user_id=owner.id, property_id=p.id) for p in properties)
    return properties, rooms, beds


STAFF_ROLES = {
    'WARDEN': ('OPERATIONS', 'Residence Warden'), 'ACCOUNTANT': ('FINANCE', 'Property Accountant'),
    'SECURITY': ('SECURITY', 'Shift Security Officer'), 'MAINTENANCE': ('MAINTENANCE', 'Facilities Technician'),
}


def create_staff(db, properties, users, locked_hash, today):
    city_roles = {
        'darshan.patel': 'Ahmedabad', 'hetal.shah': 'Gandhinagar', 'ramesh.solanki': 'Mehsana',
        'sanjay.parmar': 'Rajkot',
    }
    entries = [
        (user, [p for p in properties if p.city == city_roles[handle]] if handle in city_roles else properties, 'ACTIVE')
        for handle, user in users.items() if user.role_id in STAFF_ROLES
    ]
    technicians = {}
    for pi, prop in enumerate(properties):
        for ri, role in enumerate(('WARDEN', 'SECURITY', 'MAINTENANCE')):
            index = pi * 3 + ri
            key = f'staff:{prop.id}:{role}'
            first, last = person(index + 52, 'female' if index % 4 == 0 else 'male')
            user = User(id=seed_id(key), full_name=f'{first} {last}', email=f'{first.lower()}.{last.lower()}.{index+1}{EMAIL_SUFFIX}',
                        role_id=role, is_active=True, password_setup_pending=True, password_hash=locked_hash)
            db.add(user)
            if role == 'MAINTENANCE':
                technicians[prop.id] = users['sanjay.parmar'] if prop.city == 'Rajkot' else user
            entries.append((user, [prop], 'ON_LEAVE' if ri != 2 and pi % 7 == 3 else 'ACTIVE'))
    db.flush()
    for index, (user, scope, status) in enumerate(entries):
        department, title = STAFF_ROLES[user.role_id]
        db.add(StaffProfile(id=seed_id(f'profile:{user.id}'), user_id=user.id, employee_code=f'STA-GJ-{index+1:03d}',
                            phone=f'00000{index+1:05d}', department=department, designation=title,
                            status=status, joining_date=today-timedelta(days=370+(index%15)*10),
                            address={'city':scope[0].city, 'state':'Gujarat', 'country':'India'}, emergency_contact={}))
        db.add_all(PropertyAssignment(user_id=user.id, property_id=p.id) for p in scope)
    db.flush()
    return technicians


def tenant_record(index, prop, move_in, *, account=None, stay=None):
    gender = prop.gender_policy if prop.gender_policy != 'unisex' else ('female' if index % 2 else 'male')
    if account:
        first, last = account.full_name.split(' ', 1)
        gender = 'female' if first == 'Riya' else 'male'
    else:
        first, last = person(index, gender)
    entry = dict(firstName=first, lastName=last, phone=f'00001{index+1:05d}', gender=gender.upper(),
                 propertyName=prop.name, city=prop.city, state='Gujarat', postalCode=prop.postal_code, country='India',
                 addressLine1=f'Fictional correspondence address, {prop.locality}', moveInDate=str(move_in),
                 occupation=('University student', 'IT support associate', 'Graduate trainee', 'Lab technician')[index % 4])
    tenant = Tenant(id=seed_id(f'tenant:{index}'), tenant_code=f'TEN-GJ-{index+1:04d}', user_id=account.id if account else None,
                    email=account.email if account else f'{first.lower()}.{last.lower()}.resident{index+1}{EMAIL_SUFFIX}',
                    property_id=prop.id, status='ACTIVE' if stay else 'CHECKED_OUT', source='DIRECT',
                    data=entry, created_at=timestamp(move_in))
    if stay:
        _, building, floor, room, bed = stay
        tenant.room_id, tenant.bed_id = room.id, bed.id
        tenant.data.update(buildingName=building.name, floorName=floor.name, roomNumber=room.room_number,
                           bedLabel=bed.label, roomRent=int(bed.rent), securityDeposit=int(room.security_deposit))
    return tenant


def create_tenants(db, properties, beds, users, today, random, admin):
    tenants, occupancy, activities = [], [], []
    accounts_by_property = {0: 'dhruv.patel', 4: 'riya.shah', 11: 'harsh.prajapati'}
    for pi, prop in enumerate(properties):
        candidates = [entry for entry in beds if entry[0] is prop and entry[4].status == 'AVAILABLE']
        random.shuffle(candidates)
        capacity = sum(entry[0] is prop for entry in beds)
        count = min(len(candidates)-2, round(capacity * (0.73 + (pi % 5) * 0.025)))
        for n, stay in enumerate(candidates[:count]):
            index = len(tenants)
            user = users[accounts_by_property[pi]] if n == 0 and pi in accounts_by_property else None
            move_in = today - timedelta(days=75+(index*13)%530) if not user else today-timedelta(days=370)
            tenant = tenant_record(index, prop, move_in, account=user, stay=stay)
            if n > 0 and index % 21 == 0:
                tenant.status = 'NOTICE_PERIOD'
                tenant.data['expectedMoveOutDate'] = str(today + timedelta(days=15))
            tenants.append(tenant)
            occupancy.append(Occupancy(bed_id=tenant.bed_id, tenant_id=tenant.id, room_id=tenant.room_id,
                                       property_id=prop.id, created_at=timestamp(move_in)))
            activities.append(TenantActivity(tenant_id=tenant.id, actor_user_id=admin.id, actor_name=admin.full_name,
                                             action='Room assigned', description=f'Allocated {stay[4].label} in room {stay[3].room_number}.', occurred_at=timestamp(move_in)))

    current_move_ins = {tenant.bed_id: datetime.fromisoformat(tenant.data['moveInDate']).date() for tenant in tenants}
    history_beds = {p.id: iter([entry for entry in beds if entry[0].id == p.id]) for p in properties}
    for n in range(68):
        prop = properties[n % len(properties)]
        move_out = today - timedelta(days=18 + n * 4)
        history = next(history_beds[prop.id])
        if current_start := current_move_ins.get(history[4].id):
            move_out = min(move_out, current_start - timedelta(days=2))
        move_in = move_out - timedelta(days=90 + n % 70)
        tenant = tenant_record(len(tenants), prop, move_in)
        tenant.data.update(actualMoveOutDate=str(move_out), roomRent=int(history[4].rent), securityDeposit=int(history[4].rent))
        tenants.append(tenant)
        for action, description, day in (
            ('Room assigned', f'Allocated {history[4].label} in room {history[3].room_number}.', move_in),
            ('Status changed', 'ACTIVE → CHECKED_OUT. Bed released after inspection.', move_out),
        ):
            activities.append(TenantActivity(tenant_id=tenant.id, actor_user_id=admin.id, actor_name=admin.full_name,
                                             action=action, description=description, occurred_at=timestamp(day)))
    db.add_all(tenants)
    db.flush()
    db.add_all(occupancy + activities)
    db.flush()
    return tenants


def create_inquiries(db, properties, tenants, today, admin):
    by_property = {p.id: p for p in properties}
    messages = (
        'Looking for a bed near my classes with a desk and quiet study hours.',
        'I need to move closer to the office next month. Is laundry included?',
        'Could I visit on Saturday and see a two-sharing room?',
        'I am comparing budget rooms and would like to know the meal schedule.',
        'A furnished room for a six-month training placement would suit me.',
        'Is there an available room with an attached bathroom and Wi-Fi?',
    )
    for index in range(172):
        tenant = tenants[index * 3] if index < 38 else None
        prop = by_property[tenant.property_id] if tenant else properties[index % len(properties)]
        first, last = (tenant.data['firstName'], tenant.data['lastName']) if tenant else person(index+210, 'female' if index % 2 else 'male')
        email = tenant.email if tenant else f'{first.lower()}.{last.lower()}.enquiry{index+1}{EMAIL_SUFFIX}'
        created = ((datetime.fromisoformat(tenant.data['moveInDate']).date()-timedelta(days=9)) if tenant
                   else today - timedelta(days=(index * 13) % 105 + 5))
        applicant_type = 'STUDENT' if index % 3 else 'WORKING_PROFESSIONAL'
        status = 'CONVERTED' if tenant else ('SUBMITTED', 'CONTACTED', 'SHORTLISTED', 'APPROVED', 'REJECTED', 'WITHDRAWN')[index % 6]
        key = f'{PREFIX}inquiry-{index+1:03d}'
        inquiry = Inquiry(id=seed_id(key), kind='GENERAL', applicant_type=applicant_type,
                          preferred_city=prop.city, property_id=prop.id, email=email, status=status,
                          user_id=tenant.user_id if tenant else None, tenant_id=tenant.id if tenant else None,
                          data={'fullName':f'{first} {last}', 'phone':f'00002{index+1:05d}',
                                'mobileNumber':f'00002{index+1:05d}', 'gender':('FEMALE' if index % 2 else 'MALE'),
                                'propertyName':prop.name, 'message':messages[index % len(messages)],
                                'expectedMoveInDate':tenant.data['moveInDate'] if tenant else str(today+timedelta(days=7+index%30))},
                          created_at=timestamp(created), updated_at=timestamp(created+timedelta(days=2 if status!='SUBMITTED' else 0)),
                          idempotency_key=key, request_digest=digest(key))
        db.add(inquiry)
        steps = ['SUBMITTED']
        if status == 'CONVERTED':
            steps += ['CONTACTED', 'APPROVED', 'CONVERTED']
        elif status != 'SUBMITTED':
            steps += ['CONTACTED'] if status in {'SHORTLISTED', 'APPROVED'} else []
            steps.append(status)
        for offset, step in enumerate(steps):
            inquiry.events.append(InquiryStatusEvent(previous=steps[offset-1] if offset else None, status=step,
                                  actor_user_id=admin.id if offset else None, actor_name=admin.full_name if offset else 'Guest',
                                  note='Accommodation preferences confirmed.' if step == 'CONTACTED' else None,
                                  occurred_at=timestamp(created+timedelta(days=offset))))
        if tenant:
            db.flush()
            tenant.inquiry_id, tenant.source = inquiry.id, 'INQUIRY'


def create_finance(db, properties, tenants, admin, today):
    from datetime import date
    from decimal import Decimal

    properties_by_id = {prop.id: prop for prop in properties}
    months = [date((today.year*12+today.month-1-i)//12, (today.month-1-i)%12 + 1, 1) for i in range(11, -1, -1)]
    pending_payments = []
    reps = {account_id('dhruv.patel'): 'paid', account_id('riya.shah'): 'partial', account_id('harsh.prajapati'): 'unpaid'}
    for index, tenant in enumerate(tenants):
        move_in = date.fromisoformat(tenant.data['moveInDate'])
        move_out = date.fromisoformat(tenant.data['actualMoveOutDate']) if tenant.status == 'CHECKED_OUT' else today
        rent = Decimal(tenant.data['roomRent'])
        prop = properties_by_id[tenant.property_id]
        for month in months:
            if month.replace(day=28) < move_in or month > move_out:
                continue
            issue = max(month, move_in)
            if issue.month != month.month or issue > move_out:
                continue
            label = month.strftime('%Y-%m')
            key = f'{PREFIX}invoice-{index+1:04d}-{label}'
            electricity = Decimal(350) if index % 7 == 2 else Decimal(0)
            discount = Decimal(250) if index % 13 == 3 else Decimal(0)
            invoice = Invoice(id=seed_id(key), invoice_number=f'INV-GJ-{month:%Y%m}-{index+1:04d}', tenant_id=tenant.id,
                              property_id=prop.id, snapshot={'tenantName':f"{tenant.data['firstName']} {tenant.data['lastName']}",
                                  'tenantCode':tenant.tenant_code, 'propertyName':prop.name, 'roomId':tenant.room_id,
                                  'roomNumber':tenant.data.get('roomNumber'), 'bedLabel':tenant.data.get('bedLabel')},
                              billing_period=label, issue_date=issue, due_date=issue+timedelta(days=5), subtotal=rent+electricity,
                              discount=discount, late_fee=0, total=rent+electricity-discount, created_by=admin.id,
                              request_key=key, request_digest=digest(key), created_at=timestamp(issue),
                              cancelled=index % 47 == 10 and month == months[-1] and tenant.user_id not in reps)
            invoice.items.append(InvoiceItem(position=0, type='RENT', description='Monthly accommodation rent', amount=rent))
            if electricity:
                invoice.items.append(InvoiceItem(position=1, type='ELECTRICITY', description='Shared electricity contribution', amount=electricity))
            db.add(invoice)
            choice = reps.get(tenant.user_id) if month == months[-1] else None
            if choice in {'partial', 'unpaid'}:
                invoice.due_date = today + timedelta(days=7)
            if not choice:
                choice = ('unpaid' if index % (6 if month == months[-1] else 37) == 1 else
                          'partial' if index % (7 if month == months[-1] else 41) == 3 else 'paid')
            if not invoice.cancelled and choice != 'unpaid':
                pending_payments.append((invoice, invoice.total if choice=='paid' else (invoice.total/2).quantize(Decimal('.01')),
                                         min(today, issue+timedelta(days=(index % 5))), index))
    db.flush()
    for invoice, amount, paid, index in pending_payments:
        key = invoice.request_key.replace('invoice', 'payment')
        payment = add_successful_payment(db, invoice, admin.id, amount, paid,
                                         ('UPI', 'BANK_TRANSFER', 'CASH')[index%3], '', 'Synthetic manual ledger entry.', key, digest(key))
        payment.created_at = timestamp(paid)
    expense_types = (
        ('ELECTRICITY', 'Common-area and room electricity bill', 8300),
        ('CLEANING', 'Housekeeping supplies and scheduled deep cleaning', 3700),
        ('INTERNET', 'Residence broadband service', 1850),
        ('MAINTENANCE', 'Fixtures, consumables and preventive repairs', 2700),
        ('WATER', 'Water supply and purifier service', 2400),
        ('SALARY', 'Monthly residence operations payroll', 23400),
    )
    for pi, prop in enumerate(properties):
        for month in months:
            for offset, (category, description, amount) in enumerate(expense_types):
                when = min(today, month.replace(day=3+offset*3))
                key = f'{PREFIX}expense-{pi+1:02d}-{month:%Y%m}-{offset}'
                db.add(Expense(id=seed_id(key), expense_number=f'EXP-GJ-{pi+1:02d}-{month:%Y%m}-{offset}',
                               property_id=prop.id, property_name=prop.name, category=category, description=description,
                               amount=amount+((pi*127+month.month*83)%1475), expense_date=when,
                               vendor='Fictional residence services', payment_method='BANK_TRANSFER',
                               status='PENDING' if month==months[-1] and (pi+offset)%5==0 else 'PAID',
                               created_by=admin.id, request_key=key, request_digest=digest(key), created_at=timestamp(when)))
    db.flush()


ISSUES = (
    ('PLUMBING', 'Washbasin tap drips continuously', 'Water is dripping from the washbasin tap after closing it. Please inspect the washer.', 'Replaced the washer and checked the tap after closing.'),
    ('ELECTRICAL', 'Ceiling fan runs slowly', 'The ceiling fan now runs at the same slow speed on every setting.', 'Replaced the regulator and confirmed each speed setting.'),
    ('INTERNET', 'Wi-Fi drops during evening calls', 'The connection falls off briefly during calls after eight in the evening.', 'Moved the access point and verified a stable connection from the room.'),
    ('FURNITURE', 'Wardrobe door rubbing against the frame', 'The left wardrobe door sticks and needs lifting to close.', 'Aligned the hinges and tested the door.'),
    ('CLEANING', 'Water collecting outside the common washroom', 'There is a small puddle in the passage after the evening cleaning round.', 'Cleared the drain and updated the cleaning checklist.'),
    ('WATER', 'Low flow at the drinking water tap', 'The common purifier is taking much longer to refill bottles.', 'Cleaned the filter inlet and verified the flow.'),
)


def create_complaints(db, properties, tenants, technician, admin, today):
    from datetime import date

    by_property = {p.id: p for p in properties}
    active = [tenant for tenant in tenants if tenant.room_id]
    riya = next(t for t in active if t.user_id == account_id('riya.shah'))
    rajkot = [t for t in active if by_property[t.property_id].city == 'Rajkot']
    pool = [riya, *rajkot[1:6], *active[::4]][:126]
    complaints, tasks, history = [], [], []
    for index, tenant in enumerate(pool):
        prop = by_property[tenant.property_id]
        category, title, description, resolution = ISSUES[index % len(ISSUES)]
        created = max(date.fromisoformat(tenant.data['moveInDate']), today - timedelta(days=7+(index*17)%145))
        if index == 0:
            created = today - timedelta(days=2)
        opened = timestamp(created)
        closed = opened + timedelta(days=3)
        assigned = technician[prop.id]
        state = ('IN_PROGRESS', 'ASSIGNED', 'RESOLVED', 'CLOSED', 'REVIEWED', 'OPEN')[index % 6]
        complete = state in {'CLOSED', 'RESOLVED'}
        assigned_state = state in {'IN_PROGRESS', 'ASSIGNED', 'CLOSED', 'RESOLVED'}
        key = f'{PREFIX}complaint-{index+1:03d}'
        item = Complaint(id=seed_id(key), code=f'CMP-GJ-{index+1:04d}', tenant_id=tenant.id, property_id=prop.id,
                         room_id=tenant.room_id, tenant_name=f"{tenant.data['firstName']} {tenant.data['lastName']}",
                         property_name=prop.name, room_number=tenant.data['roomNumber'], assigned_to=assigned.id if assigned_state else None,
                         assigned_name=assigned.full_name if assigned_state else None, category=category, title=title,
                         description=description, priority=('MEDIUM', 'LOW', 'HIGH')[index%3], status=state, source='ADMIN',
                         due_at=opened+timedelta(days=4), resolved_at=closed if complete else None,
                         closed_at=closed+timedelta(days=1) if state=='CLOSED' else None,
                         resolution_notes=resolution if complete else '', estimated_cost=650 if assigned_state else None,
                         actual_cost=450+index%7*60 if complete else None, created_by=admin.id, request_key=key,
                         request_digest=digest(key), created_at=opened, updated_at=closed if complete else opened)
        complaints.append(item)
        steps = ['OPEN']
        if state != 'OPEN':
            steps.append('REVIEWED')
        if assigned_state:
            steps += ['ASSIGNED']
        if state in {'IN_PROGRESS', 'CLOSED', 'RESOLVED'}:
            steps += ['IN_PROGRESS']
        if complete:
            steps += ['RESOLVED']
        if state == 'CLOSED':
            steps += ['CLOSED']
        for i, step in enumerate(steps):
            when = (closed if step == 'RESOLVED' else item.closed_at if step == 'CLOSED'
                    else opened+timedelta(hours=3*i))
            history.append(Event(complaint_id=item.id, actor_id=admin.id, actor_name=admin.full_name,
                                 actor_role=admin.role_id, event_type='CREATED' if not i else 'STATUS_CHANGED',
                                 message='Issue logged by residence staff.' if not i else f'Status changed to {step.lower().replace("_", " ")}.',
                                 previous_status=steps[i-1] if i else None, new_status=step, created_at=when))
        if assigned_state:
            tasks.append(Task(id=seed_id(f'task:{key}'), code=f'MT-GJ-{index+1:04d}', complaint_id=item.id,
                              assigned_to=assigned.id, assigned_name=assigned.full_name,
                              status='COMPLETED' if complete else state, priority=item.priority, scheduled_date=created+timedelta(days=1),
                              due_at=item.due_at, estimated_cost=item.estimated_cost, actual_cost=item.actual_cost,
                              parts_used='Routine repair materials' if complete else '', resolution_notes=item.resolution_notes,
                              completed_at=closed if complete else None, created_at=opened+timedelta(hours=6)))
            history.append(Comment(complaint_id=item.id, actor_id=admin.id, actor_name=admin.full_name,
                                   actor_role=admin.role_id, visibility='PUBLIC', created_at=opened+timedelta(hours=7),
                                   message='The facilities team will arrange an inspection with the residence warden.'))
        elif state == 'REVIEWED':
            tasks.append(pending_task(item))
        if complete:
            history.append(Comment(complaint_id=item.id, actor_id=assigned.id, actor_name=assigned.full_name,
                                   actor_role=assigned.role_id, visibility='PUBLIC', created_at=closed, message=resolution))
    db.add_all(complaints)
    db.flush()
    db.add_all(tasks + history)
    db.flush()
    return complaints


def pending_task(complaint):
    return Task(id=seed_id(f'task:{complaint.request_key}'),
                code=complaint.code.replace('CMP-', 'MT-', 1), complaint_id=complaint.id,
                status='PENDING', priority=complaint.priority, due_at=complaint.due_at,
                created_at=complaint.created_at+timedelta(hours=3))
