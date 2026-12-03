(() => {
  const cancelForm = document.querySelector('[data-reservation-cancel-form]');
  if (cancelForm) {
    const confirmation = cancelForm.querySelector('input[name="confirm"]');
    const submit = cancelForm.querySelector('[data-reservation-cancel-submit]');
    if (confirmation && submit) {
      const syncConfirmation = () => { submit.disabled = !confirmation.checked; };
      const category = cancelForm.querySelector('[name="category"]');
      const notice = cancelForm.querySelector('[data-cancellation-notice]');
      category?.addEventListener('change', () => {
        confirmation.checked = false;
        syncConfirmation();
        if (!notice) return;
        const money = new Intl.NumberFormat('vi-VN').format(Number(notice.dataset.keep)) + 'đ';
        const text = {
          change_of_mind:`Bạn tự hủy do đổi ý: khoản cọc ${money} không được hoàn theo chính sách đã đồng ý. Tiền chuyển dư vẫn được đối chiếu để hoàn nếu có.`,
          support:'Vui lòng trình bày lý do và thời điểm phát sinh. Chủ trọ sẽ xem xét hỗ trợ hoàn toàn bộ hoặc một phần tiền cọc và phản hồi trong 48 giờ.',
          owner_issue:'Chủ trọ sẽ đối chiếu việc giao phòng và trao đổi khoản hoàn, phạt cọc nếu thuộc trách nhiệm của chủ trọ.',
          exception:'Vui lòng liên hệ chủ trọ để đối chiếu nguyên nhân và giải quyết tiền cọc.'
        };
        if (text[category.value]) notice.querySelector('[data-cancellation-summary]').textContent = text[category.value];
      });
      confirmation.addEventListener('change', syncConfirmation);
      window.addEventListener('pageshow', syncConfirmation);
      cancelForm.addEventListener('submit', event => {
        if (!confirmation.checked) {
          event.preventDefault();
          syncConfirmation();
          confirmation.focus();
          confirmation.reportValidity();
        }
      });
      syncConfirmation();
    }
  }

  document.querySelectorAll('[data-resolution-form]').forEach(form => {
    const confirm = form.querySelector('[data-resolution-confirm]');
    const submit = form.querySelector('[data-resolution-submit]');
    const sync = () => { submit.disabled = !confirm.checked; };
    confirm.addEventListener('change', sync);
    window.addEventListener('pageshow', sync);
    form.addEventListener('submit', event => {
      if (!confirm.checked) { event.preventDefault(); sync(); confirm.focus(); }
    });
    sync();
  });

  const card = document.querySelector('[data-reservation-status]');
  if (!card || (!['awaiting','pending','held'].includes(card.dataset.state)
      && !['open','proposed','disputed'].includes(card.dataset.reviewState)
      && !(Number(card.dataset.balance)>0)
      && !(Number(card.dataset.compensationRemaining)>0))) return;
  const stamp = value => value ? new Date(value).getTime() : 0;
  let timer;
  const poll = async () => {
    if (document.hidden) { timer=setTimeout(poll,10000); return; }
    try {
      const response = await fetch(card.dataset.reservationStatus,{credentials:'same-origin',cache:'no-store'});
      if(response.ok) {
        const data=await response.json();
        if(data.status!==card.dataset.state || data.settlement!==card.dataset.settlement || Number(data.received)!==Number(card.dataset.received)
          || data.change_status!==card.dataset.changeStatus
          || data.review_state!==card.dataset.reviewState
          || Number(data.balance)!==Number(card.dataset.balance)
          || Number(data.refunded)!==Number(card.dataset.refunded)
          || stamp(data.review_due_at)!==stamp(card.dataset.reviewDue)
          || stamp(data.payout_due_at)!==stamp(card.dataset.payoutDue)
          || stamp(data.review_proposed_at)!==stamp(card.dataset.reviewRevision)
          || Number(data.compensation_paid)!==Number(card.dataset.compensationPaid)
          || stamp(data.planned_arrival_at)!==stamp(card.dataset.plannedArrival)) {
          window.location.reload(); return;
        }
      }
    } catch (_) { /* Keep the displayed state; a failed request never confirms payment. */ }
    timer=setTimeout(poll,10000);
  };
  timer=setTimeout(poll,10000);
  window.addEventListener('pagehide',()=>clearTimeout(timer));
})();
