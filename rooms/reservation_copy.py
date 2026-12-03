"""Customer wording for generated history, preserving the original owner audit trail."""
def customer_event_message(record):
    messages={
        'Đã tạo yêu cầu đặt phòng':'Vui lòng thanh toán cọc trong thời hạn để giữ phòng.',
        'Hết thời gian thanh toán':'Thời hạn thanh toán cọc đã kết thúc. Bạn có thể gửi yêu cầu đặt phòng mới.',
        'Hết hạn giữ phòng':'Thời hạn giữ phòng đã kết thúc. Vui lòng liên hệ chủ trọ về tiền cọc.',
        'Khách đã đến nhận phòng':'Vui lòng hoàn tất hợp đồng thuê phòng với chủ trọ.',
        'Có khoản chuyển thêm':'Khoản chuyển thêm cần được đối chiếu để hoàn. Vui lòng liên hệ chủ trọ.',
        'Cọc chờ hoàn':'Khoản chuyển đang chờ hoàn. Vui lòng kiểm tra tài khoản nhận hoàn và liên hệ chủ trọ.',
        'Đã ghi nhận chi trả phạt cọc':'Chủ trọ đã chuyển khoản phạt cọc cho bạn.',
        'Đã ghi nhận đồng ý kết quả đối chiếu':'Bạn đã đồng ý kết quả đối chiếu tiền cọc.',
    }
    if record.title in messages:return messages[record.title]
    text=record.message
    replacements={
        'Phòng được giải phóng. ':'',
        'Tiền cọc chờ hai bên đối chiếu nguyên nhân và thống nhất kết quả; chưa ghi nhận đã hoàn tiền.':'Tiền cọc đang chờ đối chiếu.',
        'Chưa tự khấu trừ thêm tiền cọc. ':'',
        ' Tiền chuyển sang chờ hoàn; chưa ghi nhận đã hoàn.':' Tiền cọc đang chờ hoàn.',
        ', không ghi nhận thu lần nữa.':'.',
    }
    for old,new in replacements.items():text=text.replace(old,new)
    return text
