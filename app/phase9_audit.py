"""Read-only reconciliation of seeded records, balances, scopes and media."""

from sqlalchemy import text

from app.modules.properties.storage import storage


COUNTS = {
    'properties': "SELECT count(*) FROM properties WHERE id LIKE 'phase9-%'",
    'buildings': "SELECT count(*) FROM buildings WHERE property_id LIKE 'phase9-%'",
    'floors': "SELECT count(*) FROM floors WHERE building_id LIKE 'phase9-%'",
    'rooms': "SELECT count(*) FROM rooms WHERE id LIKE 'phase9-%'",
    'beds': "SELECT count(*) FROM beds WHERE room_id LIKE 'phase9-%'",
    'occupied_beds': "SELECT count(*) FROM tenant_occupancies WHERE property_id LIKE 'phase9-%'",
    'available_beds': """SELECT count(*) FROM beds b JOIN rooms r ON r.id=b.room_id
        LEFT JOIN tenant_occupancies o ON o.bed_id=b.id WHERE r.id LIKE 'phase9-%'
        AND r.status='AVAILABLE' AND b.archived_at IS NULL AND b.status='AVAILABLE' AND o.bed_id IS NULL""",
    'staff': "SELECT count(*) FROM staff_profiles WHERE employee_code LIKE 'STA-GJ-%'",
    'invoices': "SELECT count(*) FROM finance_invoices WHERE property_id LIKE 'phase9-%'",
    'invoice_items': "SELECT count(*) FROM finance_invoice_items x JOIN finance_invoices i ON i.id=x.invoice_id WHERE i.property_id LIKE 'phase9-%'",
    'payments_and_receipts': "SELECT count(*) FROM finance_payments WHERE property_id LIKE 'phase9-%'",
    'expenses': "SELECT count(*) FROM finance_expenses WHERE property_id LIKE 'phase9-%'",
    'complaints': "SELECT count(*) FROM complaints WHERE property_id LIKE 'phase9-%'",
    'comments': "SELECT count(*) FROM complaint_comments c JOIN complaints x ON x.id=c.complaint_id WHERE x.property_id LIKE 'phase9-%'",
    'complaint_history_events': "SELECT count(*) FROM complaint_events e JOIN complaints x ON x.id=e.complaint_id WHERE x.property_id LIKE 'phase9-%'",
    'maintenance_tasks': "SELECT count(*) FROM maintenance_tasks t JOIN complaints x ON x.id=t.complaint_id WHERE x.property_id LIKE 'phase9-%'",
    'property_images': "SELECT count(*) FROM property_images WHERE property_id LIKE 'phase9-%'",
    'room_images': "SELECT count(*) FROM room_images WHERE room_id LIKE 'phase9-%'",
    'complaint_images': "SELECT count(*) FROM complaint_attachments a JOIN complaints c ON c.id=a.complaint_id WHERE c.property_id LIKE 'phase9-%'",
}

CHECKS = {
    'capacity_mismatch': """SELECT count(*) FROM rooms r WHERE r.id LIKE 'phase9-%' AND capacity !=
        (SELECT count(*) FROM beds b WHERE b.room_id=r.id AND b.archived_at IS NULL)""",
    'occupancy_mismatch': """SELECT count(*) FROM tenants t JOIN properties p ON p.id=t.property_id
        LEFT JOIN tenant_occupancies o ON o.tenant_id=t.id LEFT JOIN beds b ON b.id=o.bed_id
        WHERE p.id LIKE 'phase9-%' AND ((t.status IN ('ACTIVE','NOTICE_PERIOD') AND
        (o.bed_id IS NULL OR (t.bed_id,t.room_id,t.property_id) IS DISTINCT FROM (o.bed_id,o.room_id,o.property_id)
        OR b.status != 'AVAILABLE' OR (p.gender_policy != 'unisex' AND p.gender_policy != lower(t.data->>'gender'))))
        OR (t.status='CHECKED_OUT' AND o.bed_id IS NOT NULL))""",
    'conversion_mismatch': """SELECT count(*) FROM inquiries i LEFT JOIN tenants t ON t.id=i.tenant_id
        WHERE i.idempotency_key LIKE 'phase9-%' AND i.status='CONVERTED'
        AND (t.inquiry_id IS DISTINCT FROM i.id OR t.property_id IS DISTINCT FROM i.property_id OR t.email IS DISTINCT FROM i.email)""",
    'invoice_mismatch': """SELECT count(*) FROM finance_invoices i WHERE i.property_id LIKE 'phase9-%' AND
        (i.subtotal IS DISTINCT FROM (SELECT sum(amount) FROM finance_invoice_items x WHERE x.invoice_id=i.id)
        OR (SELECT coalesce(sum(amount),0) FROM finance_payments p WHERE p.invoice_id=i.id AND p.status='SUCCESS')>i.total
        OR EXISTS (SELECT 1 FROM finance_payments p WHERE p.invoice_id=i.id AND
        (p.source<>'MANUAL' OR p.payment_date<i.issue_date OR i.cancelled)))""",
    'provider_orders': "SELECT count(*) FROM finance_payment_orders WHERE property_id LIKE 'phase9-%'",
    'staff_scope_mismatch': """SELECT count(*) FROM maintenance_tasks t JOIN complaints c ON c.id=t.complaint_id
        WHERE c.property_id LIKE 'phase9-%' AND t.assigned_to IS NOT NULL AND NOT EXISTS (SELECT 1 FROM auth_property_assignments a
        WHERE a.user_id=t.assigned_to AND a.property_id=c.property_id)""",
    'rooms_without_gallery': "SELECT count(*) FROM rooms r WHERE id LIKE 'phase9-%' AND NOT EXISTS (SELECT 1 FROM room_images i WHERE i.room_id=r.id)",
    'properties_without_gallery': "SELECT count(*) FROM properties p WHERE id LIKE 'phase9-%' AND NOT EXISTS (SELECT 1 FROM property_images i WHERE i.property_id=p.id)",
}


def audit(db):
    def grouping(query):
        return dict(db.execute(text(query)).all())

    stats = {key:db.scalar(text(sql)) for key, sql in COUNTS.items()}
    stats['occupancy_percent'] = round(100*stats['occupied_beds']/stats['beds'], 2) if stats['beds'] else 0
    stats['tenant_statuses'] = grouping("SELECT status,count(*) FROM tenants WHERE property_id LIKE 'phase9-%' GROUP BY status")
    stats['staff_roles'] = grouping("SELECT role_id,count(*) FROM staff_profiles s JOIN users u ON u.id=s.user_id WHERE employee_code LIKE 'STA-GJ-%' GROUP BY role_id")
    stats['inquiry_statuses'] = grouping("SELECT status,count(*) FROM inquiries WHERE idempotency_key LIKE 'phase9-%' GROUP BY status")
    stats['city_distribution'] = grouping("SELECT city,count(*) FROM properties WHERE id LIKE 'phase9-%' GROUP BY city ORDER BY city")
    date_range = db.execute(text("SELECT min(billing_period),max(billing_period) FROM finance_invoices WHERE property_id LIKE 'phase9-%'")).one()
    stats['billing_periods'] = list(date_range)
    stats['invoice_statuses'] = grouping("""WITH ledger AS (
        SELECT CASE WHEN i.cancelled THEN 'CANCELLED' WHEN coalesce(sum(p.amount),0)>=i.total THEN 'PAID'
        WHEN i.due_date<current_date THEN 'OVERDUE' WHEN coalesce(sum(p.amount),0)>0 THEN 'PARTIALLY_PAID'
        ELSE 'ISSUED' END AS status FROM finance_invoices i LEFT JOIN finance_payments p ON p.invoice_id=i.id
        AND p.status='SUCCESS' WHERE i.property_id LIKE 'phase9-%' GROUP BY i.id)
        SELECT status,count(*) FROM ledger GROUP BY status""")
    stats['complaint_statuses'] = grouping("SELECT status,count(*) FROM complaints WHERE property_id LIKE 'phase9-%' GROUP BY status")
    stats['task_statuses'] = grouping("SELECT t.status,count(*) FROM maintenance_tasks t JOIN complaints c ON c.id=t.complaint_id WHERE c.property_id LIKE 'phase9-%' GROUP BY t.status")
    checks = {key:db.scalar(text(sql)) for key, sql in CHECKS.items()}
    paths = []
    for variants in db.scalars(text("SELECT variants FROM property_images WHERE property_id LIKE 'phase9-%' UNION ALL SELECT variants FROM room_images WHERE room_id LIKE 'phase9-%'")):
        paths.extend(storage.path(item['key']) for item in variants.values())
    for key in db.scalars(text("SELECT a.id FROM complaint_attachments a JOIN complaints c ON c.id=a.complaint_id WHERE c.property_id LIKE 'phase9-%'")):
        paths.append(storage.path(f'{key.hex}/large.webp'))
    sizes = [path.stat().st_size if path.is_file() else 0 for path in paths]
    checks['missing_image_files'] = sizes.count(0)
    stats['storage_bytes'] = sum(sizes)
    return {'counts':stats, 'violations':checks}
