(() => {
  const widget = document.querySelector('[data-floating-contact]');
  if (!widget) return;
  const toggle = widget.querySelector('summary');
  const feedback = widget.querySelector('[data-contact-feedback]');
  let feedbackTimer;
  const sync = () => {
    toggle.setAttribute('aria-expanded', String(widget.open));
    toggle.setAttribute('aria-label', widget.open ? 'Đóng liên hệ' : 'Liên hệ chủ trọ');
    toggle.title = widget.open ? 'Đóng liên hệ' : 'Liên hệ chủ trọ';
  };
  widget.addEventListener('toggle', sync);
  document.addEventListener('show.bs.modal', () => { widget.open = false; });
  document.addEventListener('click', event => { if (!widget.contains(event.target)) widget.open = false; });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && widget.open) { widget.open = false; toggle.focus(); event.preventDefault(); }
  });
  widget.querySelectorAll('[data-copy-contact]').forEach(button => button.addEventListener('click', async () => {
    const phone = button.dataset.copyContact;
    let copied = false;
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(phone); copied = true; }
      else {
        const input = document.createElement('textarea');
        input.value = phone; input.readOnly = true;
        input.style.cssText = 'position:fixed;left:-9999px;top:0';
        document.body.append(input); input.select();
        copied = document.execCommand('copy'); input.remove(); button.focus();
      }
    } catch (_) { /* The visible phone number remains selectable. */ }
    feedback.textContent = copied ? 'Đã sao chép số điện thoại.' : 'Bạn có thể chọn và sao chép số phía trên.';
    feedback.classList.remove('visually-hidden');
    clearTimeout(feedbackTimer);
    feedbackTimer = setTimeout(() => feedback.classList.add('visually-hidden'), 3000);
  }));
  sync();
})();
