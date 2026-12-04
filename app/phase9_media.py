"""Import vetted demo assets through StayOps image processing and object storage."""

from functools import cache
from pathlib import Path
from uuid import uuid4

from app.modules.complaints.models import Attachment
from app.modules.inventory.models import RoomImage
from app.modules.properties.images import process
from app.modules.properties.models import PropertyImage
from app.modules.properties.storage import storage

ASSETS = Path(__file__).resolve().parents[1] / 'demo_assets' / 'phase9'


def room_category(room):
    if room.room_type == 'PREMIUM':
        return 5
    return room.capacity if room.capacity != 3 or room.id.endswith('r2') else 6


def import_media(db, properties, rooms, complaints, written):
    manifest = {}

    @cache
    def prepared(name):
        source = (ASSETS / name).read_bytes()
        return (*process(source, name, 'image/jpeg'), len(source))

    def gallery(item, names, model, foreign_key):
        manifest[item.id] = list(names)
        for position, name in enumerate(names):
            filename, dimensions, digest, variants, size = prepared(name)
            object_id = uuid4().hex
            info = {}
            for variant, (content, width, height) in variants.items():
                key = f'{object_id}/{variant}.webp'
                storage.put(key, content)
                written.append(key)
                info[variant] = {'key':key, 'width':width, 'height':height, 'bytes':len(content)}
            db.add(model(**{foreign_key: item.id}, storage_key=object_id, original_filename_display=filename,
                         image_width=dimensions[0], image_height=dimensions[1], original_file_size=size,
                         content_digest=digest, display_order=position, is_cover=position==0, variants=info))

    for index, item in enumerate(properties):
        facilities = ['facility-01.jpg', 'facility-04.jpg']
        facilities += ['facility-02.jpg', 'facility-03.jpg'] if 'Mess' in item.amenities else ['facility-05.jpg', 'facility-09.jpg']
        gallery(item, [f'exterior-{index+1:02d}.jpg', *facilities], PropertyImage, 'property_id')
    for index, (_, _, _, room) in enumerate(rooms):
        category = room_category(room)
        first = (index % 3)*6 + category
        second = ((index+1)%3)*6 + category
        gallery(room, [f'room-{first:02d}.jpg', f'room-{second:02d}.jpg'], RoomImage, 'room_id')
    for item in [complaint for complaint in complaints if complaint.category in {'PLUMBING','ELECTRICAL'}][:12]:
        name = 'facility-06.jpg' if item.category=='PLUMBING' else 'facility-12.jpg'
        content = prepared(name)[3]['large'][0]
        attachment = Attachment(id=uuid4(), complaint_id=item.id, actor_id=item.created_by,
                                file_name='washbasin-leak.jpg' if item.category=='PLUMBING' else 'ceiling-fan.jpg',
                                file_size=len(content), created_at=item.created_at)
        key = f'{attachment.id.hex}/large.webp'
        storage.put(key, content)
        written.append(key)
        db.add(attachment)
        manifest[str(item.id)] = [name]
    db.flush()
    return manifest
