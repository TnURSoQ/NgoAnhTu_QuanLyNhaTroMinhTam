"""Public policy presentation; accepted reservation terms remain immutable."""
from datetime import date
from .reservation_policies import POLICY_SECTIONS

UPDATED_ON = date(2026, 12, 3)
TOPICS = (
    ('lich-xem', 'Lịch xem phòng'), ('dat-phong', 'Đặt phòng và tiền cọc'),
    ('thanh-toan', 'Giá thuê và thanh toán'), ('nhan-phong', 'Nhận phòng và người ở'),
    ('sinh-hoat', 'Sinh hoạt và tiện ích'), ('sua-chua', 'Sửa chữa và bảo quản'),
    ('tra-phong', 'Gia hạn và trả phòng'), ('bao-mat', 'Bảo vệ thông tin'),
    ('ho-tro', 'Hỗ trợ và giải quyết phản ánh'),
)


def reservation_sections():
    replacements = {
        'Trong lúc chờ duyệt, hạn nhận phòng cũ vẫn có hiệu lực. Không tự kéo dài thời gian giữ phòng.':
            'Hạn nhận phòng cũ vẫn có hiệu lực cho đến khi chủ trọ đồng ý ngày giờ mới.',
        'Khoản phạt cọc do chủ trọ chi trả được ghi riêng, không khấu trừ vào tiền cọc phải hoàn cho khách.':
            'Khoản phạt cọc được trả thêm ngoài tiền cọc phải hoàn cho khách.',
    }
    return tuple((heading, tuple(replacements.get(item,item) for item in items)) for heading,items in POLICY_SECTIONS)
