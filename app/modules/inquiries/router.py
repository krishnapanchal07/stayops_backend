from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.rate_limit import limiter
from app.db.session import get_db
from app.modules.auth.dependencies import get_active_user, get_optional_user, require_permission, require_trusted_origin
from app.modules.inquiries import service
from app.modules.inquiries.models import Inquiry
from app.modules.inquiries.schemas import GeneralInquiry, RoomInquiry, StatusInput
from app.modules.tenants.schemas import ConvertInput
from app.modules.properties.models import Property
from app.modules.properties.service import public_scope

router = APIRouter(prefix='/inquiries', tags=['Inquiries'])


def filtered(user, query='', propertyId='', status='', applicant_type='', preferred_city=''):
    stmt = service.scoped(select(Inquiry), Inquiry, user)
    if propertyId:
        stmt = stmt.where(Inquiry.property_id == propertyId)
    if status:
        stmt = stmt.where(Inquiry.status == status)
    if applicant_type:
        stmt = stmt.where(Inquiry.applicant_type == applicant_type)
    if preferred_city:
        stmt = stmt.where(Inquiry.preferred_city == preferred_city)
    if query:
        needle = '%' + query.replace('%', r'\%').replace('_', r'\_') + '%'
        stmt = stmt.where(or_(Inquiry.email.ilike(needle), Inquiry.data['fullName'].as_string().ilike(needle),
            Inquiry.data['listingTitle'].as_string().ilike(needle), Inquiry.data['phone'].as_string().ilike(needle)))
    return stmt


def page(db, stmt, user, offset, limit, sort_by='createdAt', direction='desc'):
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    column = {'createdAt': Inquiry.created_at, 'fullName': Inquiry.data['fullName'].as_string(),
              'email': Inquiry.email, 'status': Inquiry.status, 'property': Inquiry.data['propertyName'].as_string(),
              'applicantType': Inquiry.applicant_type}[sort_by]
    items = db.scalars(stmt.order_by(column.asc() if direction == 'asc' else column.desc(), Inquiry.id)
        .offset(offset).limit(limit)).all()
    return {'items': [service.output(i, user.role_id == 'TENANT') for i in items], 'total': total, 'offset': offset, 'limit': limit}


@router.post('', status_code=201, dependencies=[Depends(require_trusted_origin)])
def create(payload: RoomInquiry, request: Request, db: Session = Depends(get_db), user=Depends(get_optional_user),
           key: str | None = Header(None, alias='Idempotency-Key', min_length=16, max_length=128)):
    limiter.auth(request, 'room-inquiry', str(payload.email))
    return service.output(service.create(db, payload, user, key))


@router.post('/general', status_code=201, dependencies=[Depends(require_trusted_origin)])
def general(payload: GeneralInquiry, request: Request, db: Session = Depends(get_db), user=Depends(get_optional_user),
            key: str | None = Header(None, alias='Idempotency-Key', min_length=16, max_length=128)):
    limiter.auth(request, 'general-inquiry', str(payload.email))
    return service.output(service.create(db, payload, user, key, general=True))


@router.get('')
def listing(db: Session = Depends(get_db), user=Depends(require_permission('INQUIRY_VIEW')),
            offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
            query: str = Query('', max_length=120), propertyId: str = Query('', max_length=64), status: str = Query('', max_length=24),
            applicantType: str = Query('', max_length=24), preferredCity: str = Query('', max_length=100),
            sortBy: Literal['createdAt','fullName','email','status','property','applicantType'] = 'createdAt',
            sortDirection: Literal['asc','desc'] = 'desc'):
    return page(db, filtered(user, query, propertyId, status, applicantType, preferredCity), user, offset, limit, sortBy, sortDirection)


@router.get('/summary')
def summary(db: Session = Depends(get_db), user=Depends(require_permission('INQUIRY_VIEW'))):
    sub = filtered(user).subquery()
    counts = dict(db.execute(select(sub.c.status, func.count()).group_by(sub.c.status)).all())
    return {'total': sum(counts.values()), **{s.lower(): counts.get(s, 0) for s in
        ('SUBMITTED', 'CONTACTED', 'SHORTLISTED', 'APPROVED', 'CONVERTED', 'REJECTED', 'WITHDRAWN')}}


@router.get('/availability')
def availability(db: Session = Depends(get_db)):
    from app.modules.inventory.service import availability as inventory_availability
    return inventory_availability(db)


@router.get('/options/locations')
def locations(db: Session = Depends(get_db)):
    return db.scalars(public_scope(select(Property.city)).where(Property.city != '').distinct().order_by(Property.city)).all()


@router.get('/options/properties')
def property_options(city: str = Query(min_length=1, max_length=100), db: Session = Depends(get_db)):
    stmt = public_scope(select(Property.id, Property.name)).where(Property.city == city).order_by(Property.name, Property.id)
    return [dict(id=row.id, name=row.name) for row in db.execute(stmt)]


@router.get('/me')
def mine(db: Session = Depends(get_db), user=Depends(get_active_user),
         offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return page(db, select(Inquiry).where(service.ownership(user)), user, offset, limit)


@router.get('/{inquiry_id}')
def detail(inquiry_id: UUID, db: Session = Depends(get_db), user=Depends(require_permission('INQUIRY_VIEW'))):
    return service.output(service.get(db, inquiry_id, user), user.role_id == 'TENANT')


@router.patch('/{inquiry_id}/status', dependencies=[Depends(require_trusted_origin)])
def change(inquiry_id: UUID, payload: StatusInput, db: Session = Depends(get_db), user=Depends(require_permission('INQUIRY_MANAGE'))):
    return service.output(service.change(db, service.get(db, inquiry_id, user, True), payload.status, user, payload.note))


@router.post('/{inquiry_id}/withdraw', dependencies=[Depends(require_trusted_origin)])
def withdraw(inquiry_id: UUID, db: Session = Depends(get_db), user=Depends(get_active_user)):
    item = service.get(db, inquiry_id, user, True)
    if not service.owns(db, item, user):
        raise HTTPException(403, 'Only the submitting account can withdraw this inquiry.')
    return service.output(service.change(db, item, 'WITHDRAWN', user), True)


@router.post('/{inquiry_id}/convert', dependencies=[Depends(require_trusted_origin)])
def convert(inquiry_id: UUID, payload: ConvertInput, db: Session = Depends(get_db),
            user=Depends(require_permission('INQUIRY_MANAGE', 'TENANT_CREATE'))):
    return service.convert(db, service.get(db, inquiry_id, user, True), user, payload.allocateBed, payload.tenant)
