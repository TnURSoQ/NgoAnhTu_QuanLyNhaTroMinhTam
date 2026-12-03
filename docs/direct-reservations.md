# Đặt phòng trực tiếp

Khách mở chi tiết phòng, chọn **Đặt lịch xem phòng** hoặc **Đặt phòng ngay**. Hai nút mở hai form tại cùng trang; chỉ sau khi gửi đặt phòng mới đi tới trang chuyển khoản và tra cứu riêng.

## Chính sách đang áp dụng

Phiên bản chính sách `20261203-2` áp dụng cho lượt đặt mới có lịch nhận phòng. Điều kiện tiền cọc của lượt cũ được giữ nguyên; không hồi tố quy định bất lợi cho khách.

### Hủy và đối chiếu tiền cọc

- Khách xác nhận đổi ý sau khi phòng đã được giữ: xử lý khoản cọc đã thỏa thuận, tối đa 300.000đ. Tiền chuyển dư vẫn phải hoàn. Trước khi hủy, khách chọn trường hợp, đọc số tiền và tích xác nhận.
- Chưa được giữ phòng, chuyển thiếu, chuyển nhầm hoặc không còn phòng: đối chiếu để hoàn khoản thực nhận, không phạt cọc.
- Hết hạn nhận phòng: giải phóng phòng ngay và mở đối chiếu. Không tự kết luận khách có lỗi hoặc tự giữ cọc chỉ vì không đến.
- Chủ trọ xác nhận có lỗi không giao đúng phòng đã cam kết: hoàn tiền cọc và trả thêm khoản phạt cọc bằng 300.000đ. Hai khoản có nghĩa vụ và giao dịch chi riêng.
- Bất khả kháng, trở ngại khách quan, lỗi của cả hai bên hoặc có tranh chấp: ghi nhận đề nghị và đối chiếu. Chủ trọ có thể chấp thuận hoàn đủ; đề xuất hoàn một phần hoặc giữ cọc cần khách chủ động đồng ý. Im lặng không phải đồng ý. Khách có thể yêu cầu trao đổi thêm và giữ các quyền theo pháp luật.
- Phản hồi đồng ý được gắn với đúng phiên bản đề xuất đã xem bằng chữ ký; thay đổi số tiền, căn cứ hoặc phát sinh tiền chuyển thêm thì phải kiểm tra lại. Không thể dùng xác nhận cũ để chấp nhận đề xuất mới.
- Hoàn cọc và phạt cọc chỉ ghi nhận đã trả sau chuyển khoản thực tế, lưu mã tham chiếu, người ghi nhận và tài khoản nhận tại thời điểm chi. Không có lệnh tự chuyển hoàn qua ngân hàng.
- Tổng quan có công việc đối chiếu, hoàn cọc và phạt cọc chờ chi trả. Báo cáo, lịch sử và bản in tách tiền cọc, khoản xử lý theo thỏa thuận và khoản phạt cọc; không cộng vào doanh thu hóa đơn.
- Khách vẫn có thể đặt nhiều phòng cho người thân. Lịch sử liên hệ hỗ trợ đối chiếu, không tự quy kết lạm dụng. SMS OTP được đưa vào hướng phát triển. Giai đoạn hiện tại không bổ sung xác nhận email thay thế.

Migration `rooms.0027` chỉ bổ sung dữ liệu đối chiếu, nghĩa vụ phạt cọc và thông tin giao dịch chi; không thay trạng thái, thời hạn, chính sách hay giao dịch của các lượt cũ.

Căn cứ đối chiếu chính sách: [Điều 328 Bộ luật Dân sự 2015](https://vanban.chinhphu.vn/?classid=1&docid=183188&pageid=27160&typegroupid=3), [hướng dẫn xử lý vi phạm thỏa thuận đặt cọc của Hội đồng Thẩm phán](https://xaydungchinhsach.chinhphu.vn/huong-dan-xu-ly-vi-pham-thoa-thuan-dat-coc-119261021164513367.htm), Điều 24–25 [Luật Bảo vệ quyền lợi người tiêu dùng, văn bản hợp nhất 2026](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/3/47-vbhn-vpqh.pdf). Website ghi nhận thỏa thuận và chứng từ, không tự phán quyết tranh chấp.

### Thời hạn nhận phòng

Từ phiên bản ngày 03/12/2026, lượt đặt mới bắt buộc chọn ngày giờ nhận phòng trong 7 ngày tới (giờ Việt Nam). Nhận phòng trong 3 ngày được mở thanh toán ngay; trên 3 ngày phải được chủ trọ duyệt trong 24 giờ trước khi chuyển cọc. Khi được duyệt, khách có 30 phút để thanh toán, hoặc đến giờ nhận phòng nếu thời điểm đó sớm hơn.

Phòng chỉ được giữ sau khi nhận đủ cọc hợp lệ và giữ đến đúng mốc đã chọn. Yêu cầu chưa duyệt/chưa nhận đủ cọc không giữ phòng. Email duyệt có ngày giờ nhận phòng, hạn thanh toán, hướng dẫn mở QR qua trang tra cứu, và thông tin chuyển khoản khi thanh toán trực tuyến đã sẵn sàng. Không gửi lại hướng dẫn chuyển khoản đã hết hạn.

Mỗi lượt giữ phòng có thể gửi một yêu cầu đổi ngày trước hạn hiện tại; chủ trọ duyệt hoặc từ chối có lý do. Hạn cũ vẫn có hiệu lực trong lúc chờ. Ngày mới không vượt quá 7 ngày kể từ khi nhận đủ cọc; không thu cọc lần nữa. Lịch chỉ chuyển sang ngày mới khi được duyệt.

Lịch hẹn hiển thị cả lượt xem phòng và nhận phòng dự kiến, có màu/nhãn riêng, dùng chung bộ lọc và bản in lịch ngày. Nhận phòng dự kiến không chiếm lượt xem 30 phút. Lượt chưa đủ cọc được ghi rõ chưa giữ phòng.

Migration `rooms.0026` chỉ thêm thông tin lịch và duyệt, không sửa hạn giữ phòng hoặc chính sách đã chấp thuận của lượt cũ. Các dòng mô tả 72 giờ dưới đây áp dụng cho lượt cũ chưa chọn giờ nhận phòng; lượt mới dùng thời hạn đã thống nhất ở trên.

### Các lượt cũ theo điều kiện 72 giờ

Những điều kiện dưới đây chỉ mô tả phiên bản cũ đã được chấp thuận.

- Cọc đặt phòng 300.000đ, chỉ chuyển khoản. Tạo yêu cầu hoặc tải QR không giữ phòng.
- Mã chuyển khoản có tiền tố `DP`, riêng cho từng yêu cầu. Nhận đủ cọc hợp lệ mới giữ phòng 72 giờ từ thời điểm giao dịch hoàn tất đủ tiền.
- Yêu cầu chuyển khoản có hiệu lực 30 phút, không khóa phòng trong lúc chưa nhận đủ tiền. Giới hạn cơ bản 3 yêu cầu/số điện thoại và 10 yêu cầu/địa chỉ truy cập trong 15 phút. Đây là biện pháp hạn chế thao tác lặp, không thay cho xác minh danh tính.
- Một phòng chỉ có một lượt giữ phòng hoặc đã đến. Nếu hai khách cùng chuyển, lượt không còn nhận được phòng chuyển sang chờ hoàn; không ghi mất cọc cho trường hợp đó.
- Khi đã giữ phòng, các lịch xem tương lai của phòng được đóng kèm thông báo lý do và giải phóng giờ; lịch đã xem và kết quả quá khứ không bị sửa. Khi phòng mở lại, khách có thể tạo lịch mới.
- Khách hủy trước hạn: mở phòng lại ngay, tiền đã nhận chuyển sang chờ hoàn. Chủ trọ đối chiếu người chuyển gốc, tự chuyển hoàn và ghi mã giao dịch thực tế. Không có lệnh tự hoàn tiền qua ngân hàng trong website.
- Khách không hủy và không đến trong 72 giờ: tự hết hạn, mở phòng lại và ghi mất cọc theo chính sách đã đồng ý. Chủ trọ phải đánh dấu **Đã đến nhận phòng** ngay khi khách tới để dừng hạn. Trường hợp ghi nhận chậm/sai có thao tác điều chỉnh mất cọc sang chờ hoàn, bắt buộc lưu lý do.
- Chủ trọ không giao được phòng: hủy và hoàn đủ tiền thực nhận.
- Chuyển thiếu: chưa giữ phòng. Chuyển sai số tiền, sau hạn, sau khi hủy hoặc khi phòng đã được đặt: giữ lịch sử để đối chiếu/hoàn, không tự tạo hợp đồng.
- Khi lập hợp đồng từ lượt đặt hợp lệ, cọc đặt phòng chuyển thành cọc hợp đồng qua biến động nội bộ. Ô cọc đã thu ở form hợp đồng chỉ nhập khoản **thu thêm**. Số điện thoại người đại diện phải trùng khách đặt; cọc hợp đồng không thấp hơn cọc đã nhận.

Chính sách và giá chào thuê được lưu tại thời điểm tạo yêu cầu. Không xóa cọc hoặc giao dịch để sửa số liệu; dùng các biến động có lịch sử. Cọc đặt phòng được theo dõi riêng với doanh thu hóa đơn, kể cả lúc chuyển vào hợp đồng.

## Chuẩn bị thanh toán tự động khi deploy

Luồng này sử dụng webhook SePay Live đang có tại `/thanh-toan/sepay/live/`. Hệ thống dùng chung xác thực HMAC trên raw body, kiểm tra tài khoản MB nhận, chiều tiền vào và chống trùng theo mã sự kiện/tham chiếu ngân hàng. Mã `MT` dành cho hóa đơn, mã `DP` dành cho cọc đặt phòng. Một giao dịch chứa nhiều mã khác nhau không được tự gán.

Để mở QR đặt cọc trực tuyến, cần đồng thời:

1. Website công khai dùng HTTPS, `PUBLIC_SITE_URL` đúng tên miền và các thiết lập Django cho triển khai đã cấu hình.
2. `SEPAY_MODE=live`, khóa HMAC Live trong `SEPAY_WEBHOOK_SECRET`, tài khoản MB ở Cấu hình đúng tài khoản nhận đang hoạt động.
3. Webhook tiền vào trỏ tới đường dẫn trên, gửi JSON và cấu hình gửi lại khi lỗi. Nếu giới hạn theo tiền tố mã, phải nhận **cả `MT` và `DP`**, hoặc không lọc tiền tố.
4. Chạy định kỳ mỗi phút `python manage.py process_reservations` để hết hạn và gửi thông báo đã xếp hàng. Cần dịch vụ email phù hợp. Tác vụ gửi lịch hẹn hiện có cũng gọi xử lý đặt phòng; vẫn nên có lịch riêng trên server để không phụ thuộc SMTP của lịch hẹn.
5. Đối chiếu giao dịch và kiểm tra lại luồng thực tế sau khi triển khai. Khi chưa đáp ứng cấu hình, trang chỉ thông báo thanh toán đặt cọc chưa mở, không tạo giao dịch thành công giả hoặc nút xác nhận cọc thủ công.

Thư được xếp hàng sau các thay đổi, gửi qua tác vụ có thử lại; lỗi email không giữ phòng sai hoặc hủy thao tác đã lưu. Máy chủ dừng thì tác vụ cũng dừng; khi mở lại, hệ thống kiểm tra thời hạn. Không gửi khóa, OTP hay thông tin xác thực vào trang công khai.

Email thông báo hủy được gửi sau khi việc hủy đã lưu thành công; cần có lý do và xác nhận hủy riêng. Luồng gửi thư không phụ thuộc chế độ thanh toán SePay, nên vẫn hoạt động khi chạy cục bộ nếu SMTP đã cấu hình. Khi chưa có tên miền HTTPS, thư không kèm liên kết localhost. Nếu gửi lỗi, thông báo còn trong hàng đợi để gửi lại; không hoàn tác hủy và không gửi trùng thư đã thành công.

## Giao diện đặt phòng

Chính sách hiển thị theo từng nhóm và gạch đầu dòng. Khách phải tích đồng ý mới bật nút **Tiếp tục**; máy chủ cũng kiểm tra điều kiện này khi nhận biểu mẫu. Chính sách của các lượt đã tạo được giữ nguyên trong dữ liệu, phần trình bày bỏ câu mô tả kế toán nội bộ không liên quan tới khách.

Trang quản lý có các chỉ số tổng hợp, tìm kiếm, lọc trạng thái và phân trang. Nhãn sử dụng **Mã đặt**; nút **Xem** mở cửa sổ chi tiết gồm thông tin khách, phòng, cọc, thời hạn, lịch sử và các thao tác liên quan. Chủ trọ có thể hủy lượt đang chờ cọc, đang giữ phòng hoặc đã đến nhận phòng; phải có lý do và bước xác nhận riêng. Khoản cọc được xử lý theo phiên bản chính sách và nguyên nhân hủy; không ghi nhận đã hoàn chỉ bằng thao tác hủy.

Tham khảo: [SePay – Xác thực webhook](https://developer.sepay.vn/vi/sepay-webhooks/xac-thuc), [hướng dẫn webhook](https://docs.sepay.vn/tich-hop-webhooks.html).

## Báo cáo, in và xóa nhiều bản ghi

Trang Báo cáo có 7/30/60/90/365 ngày, tháng/năm hoặc khoảng ngày tùy chọn; giữ cùng phạm vi khi xuất Excel/CSV hoặc in. Doanh thu đã thu là tiền mặt và chuyển khoản hóa đơn; không cộng cọc và đối trừ. Khoảng tùy chọn lọc hóa đơn theo ngày phát hành, còn chế độ tháng/năm theo kỳ hóa đơn. Công nợ, số dư cọc và tình trạng phòng vẫn là số liệu hiện tại, có nhãn riêng.

Hóa đơn có phạm vi tất cả các kỳ; hóa đơn, hợp đồng và sửa chữa có ô chọn và in/xóa nhiều. Xóa qua màn hình kiểm tra rồi xác nhận, tối đa 200 bản ghi/lần, toàn bộ thao tác dừng nếu có một bản ghi bị chặn. Không xóa hóa đơn có lịch sử thanh toán, hợp đồng còn hiệu lực hoặc có hồ sơ liên quan, và sửa chữa chưa hủy. Các mẫu in dùng chung định dạng, bản in nhiều chứng từ ngắt trang giữa từng chứng từ. Lịch hẹn có danh sách in theo ngày đang chọn.
### Xem và in hồ sơ đặt phòng, giao dịch cọc

- Trong chi tiết đặt phòng có nút **In**, sử dụng bản in A4 riêng với thông tin khách, thời hạn, tiền cọc, lịch sử giao dịch và chính sách đã đồng ý.
- Mỗi dòng giao dịch cọc có **Xem** và **In**. Trang chi tiết hiển thị mã giao dịch cọc, loại giao dịch, số tiền, người ghi nhận, mã tham chiếu, ghi chú, thông tin đặt phòng và dữ liệu ngân hàng đã lưu nếu có.
- Phiếu in phân biệt nhận cọc, hoàn cọc, chuyển cọc vào hợp đồng, mất cọc và điều chỉnh mất cọc; không coi điều chỉnh nội bộ là khoản thu mới.
- Các trang xem/in này chỉ dành cho chủ trọ, dùng GET và không thay đổi trạng thái, số dư hay lịch sử giao dịch. Giao dịch được tra cứu đồng thời theo mã đặt phòng và ID giao dịch để tránh mở nhầm hồ sơ.

## Theo dõi xử lý sau đặt phòng

- Khách đã đến nhưng chưa ký hợp đồng được nhắc riêng ở Tổng quan và chi tiết đặt phòng; sau 24 giờ được đánh dấu cần kiểm tra. Chủ trọ hoàn tất hợp đồng hoặc hủy có lý do. Không tự hủy lượt đã đến, không tự xử lý tiền cọc.
- Phiên bản chính sách `20261203-3` bổ sung phản hồi đối chiếu trong 48 giờ, chuyển khoản hoàn trong 72 giờ sau khi thống nhất và có đủ ngân hàng, số tài khoản, tên người nhận. Đây là thời hạn dịch vụ; quyền theo pháp luật và điều kiện cọc của lượt cũ không bị thay đổi.
- Đồng hồ đối chiếu dừng khi chủ trọ gửi đề xuất, bắt đầu mốc phản hồi mới khi khách yêu cầu trao đổi thêm. Không có quy tắc im lặng đồng ý.
- Mốc chuyển tiền không bị kéo dài khi sửa tài khoản hoặc ghi nhận chuyển hoàn nhiều lần. Trạng thái trễ hạn chỉ nhắc chủ trọ, không tự đánh dấu đã trả hoặc khấu trừ tiền.
- Email có trạng thái Chờ gửi / Đang gửi / Đã gửi / Gửi thất bại. Chủ trọ có thể gửi lại thư chưa gửi thành công; giới hạn ít nhất một phút giữa hai yêu cầu. Không gửi lại thư đã thành công hoặc hướng dẫn đã hết hiệu lực.
- Lỗi email chỉ lưu mã nguyên nhân an toàn. Giao diện khách dùng nội dung ngắn gọn, giao diện chủ trọ giữ lịch sử và thông tin đối chiếu.
- Kiểm chứng giao dịch MB/SePay thật, HTTPS và tác vụ trên server để lại sau khi hoàn thiện bài, không bật thanh toán hay gửi SMS trong thay đổi này.

## Trang Chính sách công khai

Trang `/chinh-sach/` có liên kết trên menu và chân trang công khai, chia thành chín nhóm: lịch xem, đặt phòng và cọc, giá thuê và thanh toán, nhận phòng và người ở, sinh hoạt và tiện ích, sửa chữa, gia hạn và trả phòng, bảo vệ thông tin, hỗ trợ và giải quyết phản ánh. Form đặt phòng và đặt lịch có liên kết đọc chính sách, bảo vệ thông tin trước khi gửi.

Điều kiện đặt phòng lấy từ chính sách hiện hành; chỉ điều chỉnh cách trình bày, không sửa bản điều kiện khách đã đồng ý. Quy định thú cưng và cách tính nước theo cấu hình nhà trọ. Không gộp cọc đặt phòng với quyết toán cọc thuê, không công bố đơn giá điện cố định như một mức giá được pháp luật cho phép. Phần bảo vệ thông tin nêu mục đích, phạm vi tiếp cận, lưu trữ và quyền của khách, có thông tin liên hệ và liên kết văn bản pháp luật tham khảo.

## Nút liên hệ

Chủ trọ sửa số gọi, số Zalo và link Messenger tại **Cấu hình → Liên hệ**. Có tùy chọn Zalo dùng cùng số điện thoại; kênh để trống sẽ không hiển thị. Nút nổi xuất hiện ở trang công khai và trang người thuê, không xuất hiện trong khu quản lý của chủ trọ hoặc bản in.

Nút gọi dùng URI `tel:+84…` để thiết bị xử lý bằng ứng dụng gọi, không mở đường dẫn website `tel/…`. Số điện thoại cũng có nút sao chép cho người dùng máy tính. Zalo và Messenger mở liên kết liên hệ của nhà cung cấp; website không nhúng bộ chat và không tự gửi tin, gọi điện. Sau khi thêm link Messenger và lưu cấu hình, nút Messenger được hiển thị mà không sửa mã nguồn.

### Hỗ trợ hủy có lý do chính đáng

Phiên bản `20261203-4` bổ sung rõ việc hỗ trợ khách không thể nhận phòng vì lý do chính đáng, ngoài các trường hợp bất khả kháng. Form hủy có lựa chọn riêng “Có lý do chính đáng, đề nghị hỗ trợ hoàn cọc”. Khách trình bày hoàn cảnh và thời điểm phát sinh; chủ trọ xem xét hoàn toàn bộ hoặc một phần, phản hồi trong 48 giờ và trao đổi kết quả với khách. Không bắt buộc tải giấy tờ sức khỏe hoặc giấy tờ nhạy cảm lên website.

Chọn mục hỗ trợ mở đối chiếu và giải phóng phòng, chưa trừ cọc hoặc tự ghi đã hoàn. Hoàn toàn bộ có thể được chấp thuận ngay; đề xuất hoàn một phần cần khách đồng ý. Chuyển hoàn chỉ ghi nhận sau giao dịch thực tế, theo thời hạn đã công bố. Việc nêu lý do không đồng nghĩa tự được hoàn, giúp chủ trọ đối chiếu từng trường hợp thay vì áp dụng hoàn trước hạn cho mọi lượt hủy. Không thay đổi điều kiện đã chấp thuận của các lượt cũ; các lượt đã hủy vẫn có thể đề nghị đối chiếu lại.
