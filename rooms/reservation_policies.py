"""Customer-facing terms and presentation of previously accepted terms."""
import re

POLICY_VERSION = '20261203-4'
CANCELLATION_POLICY_VERSIONS = frozenset({'20261203-2', '20261203-3', POLICY_VERSION})
POLICY_SECTIONS = (
    ('Đặt cọc và giữ phòng', (
        'Cọc đặt phòng 300.000đ, thanh toán bằng chuyển khoản.',
        'Khách chọn ngày giờ nhận phòng trong 7 ngày tới, theo giờ Việt Nam (UTC+7).',
        'Nhận phòng trong 3 ngày: có thể chuyển cọc ngay. Trên 3 ngày đến tối đa 7 ngày: chủ trọ phải duyệt thời hạn trước khi chuyển cọc.',
        'Chủ trọ phản hồi trong 24 giờ. Quá hạn chưa duyệt, yêu cầu tự hết hạn và khách được thông báo qua email.',
        'Thanh toán trong 30 phút từ khi tạo yêu cầu hoặc được chủ trọ duyệt; nếu giờ nhận phòng sớm hơn thì thanh toán trước giờ đó.',
        'Sau khi nhận đủ cọc hợp lệ, phòng được giữ đến đúng ngày giờ nhận phòng đã chọn và được chấp thuận.',
        'Yêu cầu chưa thanh toán đủ cọc chưa được giữ phòng.',
    )),
    ('Nhận phòng và ký hợp đồng', (
        'Khách liên hệ chủ trọ và đến nhận phòng trước thời hạn ghi trong thông tin đặt phòng.',
        'Khi ký hợp đồng, 300.000đ đặt phòng được cộng vào tiền cọc phòng.',
        'Ngày bắt đầu tính tiền thuê được hai bên thống nhất trong hợp đồng; không tự tính tiền thuê cho thời gian chờ nhận phòng.',
    )),
    ('Hủy đặt phòng', (
        'Khoản 300.000đ là tiền đặt cọc để bảo đảm việc ký hợp đồng thuê phòng đã chọn, không phải tiền thuê trả trước.',
        'Khách đổi ý, tự hủy sau khi phòng đã được giữ: không hoàn khoản cọc 300.000đ.',
        'Khách có lý do chính đáng khiến không thể nhận phòng có thể đề nghị hỗ trợ hoàn cọc khi hủy, trình bày hoàn cảnh và thời điểm phát sinh. Chủ trọ xem xét hoàn toàn bộ hoặc một phần theo thông tin hai bên đối chiếu; không mặc định xử lý như hủy do đổi ý.',
        'Nếu chưa được giữ phòng, khoản tiền đã chuyển được đối chiếu để hoàn; tiền chuyển dư, nhầm hoặc khi phòng không còn trống không bị tính mất cọc.',
        'Nếu không đến nhận phòng đúng hẹn, khách liên hệ chủ trọ để đối chiếu và giải quyết tiền cọc.',
    )),
    ('Trách nhiệm của hai bên và trường hợp đặc biệt', (
        'Nếu phòng đã được giữ nhưng chủ trọ có lỗi, từ chối giao đúng phòng và điều kiện đã cam kết: hoàn tiền cọc đã nhận và trả thêm khoản phạt cọc bằng 300.000đ. Tiền chuyển dư cũng phải hoàn.',
        'Trường hợp bất khả kháng, trở ngại khách quan hoặc cả hai bên cùng có lỗi: hai bên đối chiếu để hoàn cọc, không phạt cọc.',
        'Lý do đề nghị hỗ trợ có thể gồm sự cố sức khỏe, việc gia đình khẩn cấp hoặc gián đoạn đi lại khiến khách không thể nhận phòng. Khách báo sớm và trao đổi thông tin cần thiết với chủ trọ; không phải mọi lý do đều là trường hợp bất khả kháng hoặc được hoàn tự động.',
        'Nếu chưa thống nhất về tiền cọc, khách có thể yêu cầu đối chiếu lại. Đề xuất hoàn một phần hoặc giữ cọc cần được khách đồng ý.',
        'Khách được bảo đảm quyền khiếu nại, hòa giải, yêu cầu giải quyết tranh chấp và bồi thường theo pháp luật.',
    )),
    ('Đổi ngày nhận phòng', (
        'Mỗi lượt đặt được gửi một yêu cầu đổi ngày trước khi hết hạn giữ phòng, kèm lý do.',
        'Ngày giờ mới phải được chủ trọ đồng ý và không quá 7 ngày kể từ khi nhận đủ cọc.',
        'Trong lúc chờ duyệt, hạn nhận phòng cũ vẫn có hiệu lực. Không tự kéo dài thời gian giữ phòng.',
    )),
    ('Hoàn cọc', (
        'Chủ trọ phản hồi đề nghị đối chiếu trong 48 giờ.',
        'Khoản hoàn được chuyển trong 72 giờ kể từ khi hai bên thống nhất số tiền và có đủ thông tin tài khoản nhận.',
        'Khách cung cấp tài khoản nhận hoàn và liên hệ chủ trọ để đối chiếu giao dịch chuyển khoản.',
        'Chủ trọ kiểm tra thông tin và thực hiện chuyển hoàn tiền cọc.',
        'Khoản chuyển sai, chuyển dư hoặc chuyển khi phòng đã được đặt cần được đối chiếu để hoàn tiền.',
        'Khoản phạt cọc do chủ trọ chi trả được ghi riêng, không khấu trừ vào tiền cọc phải hoàn cho khách.',
        'Điều kiện đã xác nhận tại thời điểm đặt phòng được giữ nguyên.',
    )),
)
POLICY = '\n\n'.join(title + '\n' + '\n'.join(items) for title, items in POLICY_SECTIONS)


def uses_cancellation_policy(booking):
    return booking.policy_version in CANCELLATION_POLICY_VERSIONS


# Compatibility for internal imports without an arrival schedule. Public booking requires one.
LEGACY_POLICY_VERSION = '20261202-2'
LEGACY_POLICY = ('Đặt cọc và giữ phòng\nCọc đặt phòng 300.000đ, thanh toán bằng chuyển khoản.\n'
    'Phòng được giữ 72 giờ kể từ khi nhận đủ tiền cọc.\n\nHủy đặt phòng\n'
    'Khách hủy qua trang tra cứu trước hạn nhận phòng được hỗ trợ hoàn đủ tiền cọc đã nhận.\n'
    'Khách không đến trong 72 giờ và không hủy trước hạn sẽ mất cọc đặt phòng.\n'
    'Nếu chủ trọ không giao được phòng, khách được hoàn đủ tiền cọc đã nhận.\n\nNhận phòng và ký hợp đồng\n'
    'Khi ký hợp đồng, 300.000đ đặt phòng được cộng vào tiền cọc phòng.\n\nHoàn cọc\n'
    'Chủ trọ đối chiếu giao dịch và thực hiện chuyển hoàn, không tự ghi nhận đã hoàn tiền.')


def policy_sections(snapshot):
    """Preserve accepted economic terms; omit an old internal accounting sentence in display."""
    if snapshot == POLICY:
        return POLICY_SECTIONS
    text = re.sub(r';?\s*không tự chuyển thành doanh thu\.?', '', snapshot or '', flags=re.IGNORECASE).strip()
    if '\n\n' in text:
        sections = []
        for block in text.split('\n\n'):
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if lines:
                sections.append((lines[0], lines[1:] or lines))
        return sections
    items = [item.strip() for item in re.split(r'(?<=[.!?])\s+', text) if item.strip()]
    return [('Chính sách đặt phòng đã đồng ý', items)] if items else []
