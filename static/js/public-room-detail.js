(() => {
  const form = document.querySelector('#roomReservationModal form');
  const consent = form?.querySelector('[name="accepted"]');
  const submit = form?.querySelector('[data-reservation-submit]');
  const updateConsent = () => { if (submit && consent) submit.disabled = !consent.checked; };
  consent?.addEventListener('change', updateConsent);
  window.addEventListener('pageshow', updateConsent);
  form?.addEventListener('submit', event => {
    if (!consent?.checked) { event.preventDefault(); consent?.focus(); }
  });
  updateConsent();
  const arrival = form?.querySelector('[name="planned_arrival_at"]');
  const guide = form?.querySelector('[data-arrival-guide]');
  const updateArrival = () => {
    if (!arrival || !guide || !arrival.value) return;
    const target = new Date(arrival.value + '+07:00');
    const hours = (target - new Date()) / 3600000;
    if (!Number.isFinite(hours) || hours <= 0 || hours > 168) {
      guide.textContent = 'Chọn ngày giờ nhận phòng trong 7 ngày tới, theo giờ Việt Nam (UTC+7).';
    } else {
      const date = new Intl.DateTimeFormat('vi-VN', {timeZone:'Asia/Ho_Chi_Minh', dateStyle:'short', timeStyle:'short'}).format(target);
      guide.textContent = hours > 72
        ? `Dự kiến nhận phòng: ${date}. Chủ trọ duyệt trong 24 giờ trước khi bạn chuyển cọc. Chưa giữ phòng trong lúc chờ duyệt.`
        : `Dự kiến nhận phòng: ${date}. Sau khi nhận đủ cọc, phòng được giữ đến thời điểm này.`;
    }
  };
  arrival?.addEventListener('change', updateArrival);
  updateArrival();
  document.querySelectorAll('#roomBookingModal, #roomReservationModal').forEach(modal => {
  modal.addEventListener('shown.bs.modal', () => {
    const input = modal.querySelector('.is-invalid') || modal.querySelector('[name=visitor_name], [name=guest_name]');
    input?.focus({preventScroll: true});
    if (input?.classList.contains('is-invalid')) {
      const body = modal.querySelector('.modal-body');
      const bounds = body.getBoundingClientRect(), target = input.getBoundingClientRect();
      if (target.top < bounds.top || target.bottom > bounds.bottom) body.scrollTop += target.top - bounds.top - 24;
    }
  });
  if (modal.dataset.openOnLoad === 'true') bootstrap.Modal.getOrCreateInstance(modal).show();
  });
})();
