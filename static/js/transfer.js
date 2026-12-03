(() => {
  'use strict';
  document.querySelectorAll('.payment-card').forEach(card => {
    const qr = card.querySelector('[data-payment-qr]');
    if (qr) {
      const failed = () => { qr.hidden = true; card.querySelector('.payment-qr-error').hidden = false; };
      qr.addEventListener('error', failed);
      if (qr.hasAttribute('src') && qr.complete && !qr.naturalWidth) failed();
    }
    const showMethod = () => {
      const input = card.querySelector('input[name="paymentMethod"]:checked');
      if (!input) return;
      card.querySelectorAll('[data-payment-panel]').forEach(panel => {
        panel.hidden = panel.dataset.paymentPanel !== input.value;
      });
      if (input.value === 'transfer' && qr && !qr.hasAttribute('src')) qr.src = qr.dataset.qrSrc;
    };
    card.querySelectorAll('input[name="paymentMethod"]').forEach(input => input.addEventListener('change', showMethod));
    showMethod();
    // Browsers can restore radio values after scripts run, including history navigation.
    window.addEventListener('pageshow', showMethod);
    const url = card.dataset.paymentStatus;
    const message = card.querySelector('.payment-poll-message');
    const button = card.querySelector('[data-check-payment]');
    if (!url || !message || !button) return;
    let timer, busy = false, stopped = false, failures = 0;
    let startedAt = Date.now();
    const schedule = () => {
      clearTimeout(timer);
      if (!stopped && !document.hidden) timer = setTimeout(check, Math.min(30000, 5000 * (failures + 1)));
    };
    async function check(manual = false) {
      if (busy || document.hidden || stopped) return;
      if (!manual && Date.now() - startedAt > 15 * 60 * 1000) {
        message.textContent = 'Bấm Kiểm tra thanh toán để cập nhật lại trạng thái.';
        return;
      }
      if (manual) startedAt = Date.now();
      busy = true;
      button.disabled = true;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      try {
        const response = await fetch(url, { credentials: 'same-origin', cache: 'no-store', signal: controller.signal });
        if (response.redirected || response.status === 403 || response.status === 401) {
          stopped = true;
          message.textContent = 'Phiên đăng nhập đã hết hạn. Vui lòng tải lại trang và đăng nhập.';
          return;
        }
        if (!response.ok) throw new Error('status unavailable');
        const data = await response.json();
        if (!Number.isSafeInteger(data.remaining) || data.remaining < 0) throw new Error('invalid status');
        failures = 0;
        if (data.remaining !== Number(card.dataset.initialRemaining)) {
          stopped = true;
          message.textContent = data.settled ? 'Đã nhận đủ tiền. Đang cập nhật hóa đơn…' : 'Đã nhận thanh toán. Đang cập nhật hóa đơn…';
          window.location.reload();
          return;
        }
        message.textContent = data.review
          ? 'Giao dịch cần kiểm tra. Vui lòng liên hệ chủ trọ trước khi chuyển thêm.'
          : 'Chưa nhận được thanh toán mới. Nếu đã chuyển khoản, vui lòng chờ cập nhật.';
      } catch {
        failures += 1;
        message.textContent = 'Chưa kiểm tra được kết nối. Bạn có thể kiểm tra lại; hóa đơn chưa được xác nhận thanh toán.';
      } finally {
        clearTimeout(timeout);
        busy = false;
        button.disabled = false;
        schedule();
      }
    }
    button.addEventListener('click', () => { clearTimeout(timer); check(true); });
    document.addEventListener('visibilitychange', () => { clearTimeout(timer); if (!document.hidden) check(); });
    window.addEventListener('pagehide', () => { stopped = true; clearTimeout(timer); });
    window.addEventListener('pageshow', event => {
      if (event.persisted) { stopped = false; startedAt = Date.now(); check(); }
    });
    schedule();
  });
  function fallbackCopy(text) {
    const input = document.createElement('textarea');
    input.value = text;
    input.style.position = 'fixed';
    input.style.opacity = '0';
    document.body.appendChild(input);
    input.focus();
    input.select();
    try {
      if (!document.execCommand('copy')) throw new Error('copy failed');
    } finally {
      input.remove();
    }
  }
  document.querySelectorAll('[data-copy-text]').forEach(button => {
    button.addEventListener('click', async () => {
      const feedback = button.closest('section').querySelector('.copy-feedback');
      try {
        const text = button.dataset.copyText;
        if (navigator.clipboard && window.isSecureContext) {
          try { await navigator.clipboard.writeText(text); }
          catch { fallbackCopy(text); }
        } else fallbackCopy(text);
        feedback.classList.remove('text-danger');
        feedback.classList.add('text-success');
        feedback.textContent = 'Đã sao chép.';
      } catch {
        feedback.classList.remove('text-success');
        feedback.classList.add('text-danger');
        feedback.textContent = 'Chưa sao chép được. Vui lòng chọn và sao chép nội dung trực tiếp.';
      } finally {
        button.focus();
      }
    });
  });
})();
