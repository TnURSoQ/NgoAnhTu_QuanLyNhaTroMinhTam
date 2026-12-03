(() => {
  const modalElement = document.getElementById('ownerReservationModal');
  let controller;
  let opener;
  modalElement?.addEventListener('hide.bs.modal', () => controller?.abort());
  modalElement?.addEventListener('hidden.bs.modal', () => opener?.focus({preventScroll: true}));

  document.addEventListener('click', async event => {
    const link = event.target.closest('[data-reservation-detail]');
    if (link && modalElement && window.bootstrap && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      controller?.abort();
      const requestController = new AbortController();
      controller = requestController;
      opener = link;
      const content = modalElement.querySelector('.modal-content');
      content.innerHTML = '<div class="modal-header"><h2 class="modal-title h5" id="ownerReservationTitle">Chi tiết đặt phòng</h2><button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Đóng"></button></div><div class="modal-body py-4 text-muted" role="status">Đang tải thông tin đặt phòng…</div>';
      bootstrap.Modal.getOrCreateInstance(modalElement).show(link);
      const url = new URL(link.href, location.href);
      url.searchParams.set('modal', '1');
      try {
        const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store', signal: requestController.signal});
        if (!response.ok || response.redirected || response.headers.get('X-Reservation-Detail') !== '1') throw new Error('detail unavailable');
        const html = await response.text();
        if (!requestController.signal.aborted && controller === requestController) content.innerHTML = html;
      } catch (error) {
        if (error.name !== 'AbortError' && controller === requestController) location.href = link.href;
      }
      return;
    }
    const cancel = event.target.closest('[data-owner-cancel-open]');
    if (cancel) {
      const editor = document.getElementById(cancel.dataset.cancelTarget);
      if (editor) {
        editor.hidden = false;
        editor.scrollIntoView({block: 'nearest', behavior: 'smooth'});
        editor.querySelector('[name="reason"]')?.focus();
      }
    }
    const back = event.target.closest('[data-cancel-back]');
    if (back) {
      const form = back.closest('[data-owner-cancel-form]');
      form.querySelector('[data-cancel-confirm]').hidden = true;
      form.querySelector('[data-cancel-reason-step]').hidden = false;
      form.querySelector('[name="reason"]').focus();
    }
  });

  document.addEventListener('submit', event => {
    const form = event.target.closest('[data-owner-cancel-form]');
    if (!form) return;
    const confirmation = form.querySelector('[data-cancel-confirm]');
    if (event.submitter?.matches('[data-confirm-cancel]') && !confirmation.hidden) return;
    event.preventDefault();
    if (!form.reportValidity()) return;
    const reason = form.querySelector('[name="reason"]');
    if (!reason.value.trim()) {
      reason.setCustomValidity('Nhập lý do hủy đặt phòng.');
      reason.reportValidity();
      return;
    }
    confirmation.querySelector('[data-cancel-reason-preview]').textContent = form.querySelector('[name="reason"]').value.trim();
    const effect = form.querySelector('[data-owner-cancel-effect]');
    if (effect) {
      const category = form.querySelector('[name="category"]')?.value;
      effect.textContent = category === 'owner_fault'
        ? `Cần hoàn ${effect.dataset.principal}đ tiền cọc và trả thêm ${effect.dataset.penalty}đ phạt cọc. Chỉ ghi nhận đã chi trả sau khi chuyển tiền thực tế.`
        : 'Tiền cọc chuyển sang chờ đối chiếu nguyên nhân và kết quả xử lý. Chưa tự xác định khách mất cọc hoặc đã được hoàn.';
    }
    form.querySelector('[data-cancel-reason-step]').hidden = true;
    confirmation.hidden = false;
    confirmation.focus();
  });
  document.addEventListener('input', event => {
    if (event.target.matches('[data-owner-cancel-form] [name="reason"]')) event.target.setCustomValidity('');
  });
})();
