"""Cloud backends preserve existing FileField names during data migration."""
from pathlib import PurePosixPath
from urllib.request import urlopen

import cloudinary
import cloudinary.api
import cloudinary.exceptions
import cloudinary.uploader
import cloudinary.utils
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from storages.backends.s3 import S3Storage
from botocore.exceptions import BotoCoreError, ClientError


class PrivateStorage(S3Storage):
    def _save(self, name, content):
        try:
            return super()._save(name, content)
        except (BotoCoreError, ClientError) as exc:
            raise OSError('Không lưu được tài liệu.') from exc

    def _open(self, name, mode='rb'):
        try:
            return super()._open(name, mode)
        except (BotoCoreError, ClientError) as exc:
            raise OSError('Không đọc được tài liệu.') from exc

    def url(self, name, *args, **kwargs):
        # Identity and contract views check Django permissions and stream the file.
        raise ValueError('Tài liệu riêng tư chỉ được đọc qua trang có kiểm tra quyền.')


class CloudinaryRoomStorage(Storage):
    @property
    def config(self):
        return {
            'cloud_name': settings.CLOUDINARY_CLOUD_NAME,
            'api_key': settings.CLOUDINARY_API_KEY,
            'api_secret': settings.CLOUDINARY_API_SECRET,
            'secure': True,
        }

    def public_id(self, name):
        name = str(name).replace('\\', '/')
        if not name.startswith('rooms/') or '..' in PurePosixPath(name).parts:
            raise ValueError('Đường dẫn ảnh phòng không hợp lệ.')
        return 'minhtam/' + str(PurePosixPath(name).with_suffix(''))

    def _save(self, name, content):
        try:
            cloudinary.uploader.upload(
                content, public_id=self.public_id(name), resource_type='image',
                type='upload', overwrite=False, unique_filename=False,
                format=PurePosixPath(name).suffix.lstrip('.').lower(),
                timeout=30, **self.config,
            )
        except cloudinary.exceptions.Error as exc:
            raise OSError('Không lưu được ảnh phòng.') from exc
        return name

    def _open(self, name, mode='rb'):
        if mode != 'rb':
            raise ValueError('Chỉ hỗ trợ đọc ảnh.')
        with urlopen(self.url(name), timeout=30) as response:
            return ContentFile(response.read(), name=name)

    def exists(self, name):
        try:
            cloudinary.api.resource(self.public_id(name), resource_type='image',
                                    type='upload', timeout=15, **self.config)
            return True
        except cloudinary.exceptions.NotFound:
            return False
        except cloudinary.exceptions.Error as exc:
            raise OSError('Không kiểm tra được ảnh phòng.') from exc

    def delete(self, name):
        try:
            cloudinary.uploader.destroy(self.public_id(name), resource_type='image',
                                        type='upload', invalidate=True, timeout=15, **self.config)
        except cloudinary.exceptions.Error as exc:
            raise OSError('Không xóa được ảnh phòng.') from exc

    def url(self, name):
        return cloudinary.utils.cloudinary_url(
            self.public_id(name), resource_type='image', type='upload',
            format=PurePosixPath(name).suffix.lstrip('.').lower(), **self.config,
        )[0]

    def size(self, name):
        try:
            return cloudinary.api.resource(self.public_id(name), resource_type='image',
                                           timeout=15, **self.config)['bytes']
        except cloudinary.exceptions.Error as exc:
            raise OSError('Không đọc được thông tin ảnh phòng.') from exc
