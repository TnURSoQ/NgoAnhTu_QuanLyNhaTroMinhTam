(() => {
  'use strict';
  const endpoint = document.currentScript?.dataset.uploadUrl;
  if (!endpoint) return;
  const sending = new WeakSet();
  document.addEventListener('submit', async event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || event.defaultPrevented || sending.has(form)) return;
    if (form.method.toLowerCase() !== 'post' || form.enctype !== 'multipart/form-data') return;
    const inputs = [...form.querySelectorAll('input[type="file"]:not(:disabled)')];
    const files = inputs.flatMap(input => [...input.files].map(file => ({ input, file })));
    if (!files.length) return;
    event.preventDefault();
    const action = new URL(form.action, location.href);
    if (action.origin !== location.origin) return;
    const csrf = form.querySelector('[name="csrfmiddlewaretoken"]')?.value;
    if (!csrf) return;
    let status = form.querySelector('[data-upload-status]');
    if (!status) {
      status = document.createElement('p');
      status.dataset.uploadStatus = '';
      status.setAttribute('role', 'status');
      form.append(status);
    }
    const button = event.submitter;
    const originalDisabled = button?.disabled;
    sending.add(form);
    if (button) button.disabled = true;
    try {
      const ids = [];
      for (let index = 0; index < files.length; index++) {
        const { input, file } = files[index];
        status.className = 'text-muted small mt-3';
        status.textContent = `Đang tải tệp ${index + 1}/${files.length}…`;
        const response = await fetch(endpoint, {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
          body: JSON.stringify({ path: action.pathname, field: input.name,
            name: file.name, size: file.size, type: file.type })
        });
        const ticket = await response.json();
        if (!response.ok) throw new Error(ticket.error || 'Chưa tải được tệp. Vui lòng thử lại.');
        const uploaded = await fetch(ticket.url, {
          method: 'PUT', credentials: 'omit', headers: { 'Content-Type': ticket.type }, body: file
        });
        if (!uploaded.ok) throw new Error('Chưa tải được tệp. Vui lòng kiểm tra kết nối và thử lại.');
        ids.push(ticket.id);
      }
      const hidden = document.createElement('input');
      hidden.type = 'hidden'; hidden.name = '_cloud_uploads'; hidden.value = JSON.stringify(ids);
      form.append(hidden);
      // Keep the original submit button value without posting the files a second time.
      if (button?.name) {
        const actionInput = document.createElement('input');
        actionInput.type = 'hidden'; actionInput.name = button.name; actionInput.value = button.value;
        form.append(actionInput);
      }
      inputs.forEach(input => { input.disabled = true; });
      status.textContent = 'Đang lưu thông tin…';
      HTMLFormElement.prototype.submit.call(form);
    } catch (error) {
      status.className = 'text-danger small mt-3';
      status.textContent = error instanceof TypeError
        ? 'Không kết nối được nơi lưu tệp. Vui lòng thử lại sau.' : error.message;
      if (button) button.disabled = originalDisabled;
      sending.delete(form);
    }
  });
})();
