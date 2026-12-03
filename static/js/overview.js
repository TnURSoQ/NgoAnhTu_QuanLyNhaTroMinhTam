(() => {
  'use strict';
  const points = document.querySelectorAll('[data-overview-tip]');
  if (!points.length) return;
  const tooltip = document.createElement('div');
  tooltip.className = 'ov-tooltip';
  tooltip.hidden = true;
  tooltip.setAttribute('aria-hidden', 'true');
  document.body.append(tooltip);
  function hide() { tooltip.hidden = true; }
  points.forEach(point => {
    const show = event => {
      tooltip.textContent = point.dataset.overviewTip;
      tooltip.hidden = false;
      const rect = point.getBoundingClientRect();
      const x = event?.clientX ?? rect.left + rect.width / 2;
      const y = event?.clientY ?? rect.top + rect.height / 2;
      tooltip.style.left = `${Math.max(12, Math.min(x + 10, innerWidth - tooltip.offsetWidth - 12))}px`;
      tooltip.style.top = `${Math.max(12, Math.min(y - tooltip.offsetHeight - 12, innerHeight - tooltip.offsetHeight - 12))}px`;
    };
    ['pointerenter', 'pointermove', 'pointerdown'].forEach(type => point.addEventListener(type, show));
    point.addEventListener('focus', () => requestAnimationFrame(() => {
      if (document.activeElement === point) show();
    }));
    point.addEventListener('blur', hide);
    point.addEventListener('pointerleave', event => { if (event.pointerType !== 'touch') hide(); });
  });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') hide(); });
  document.addEventListener('pointerdown', event => { if (!event.target.closest('[data-overview-tip]')) hide(); });
  document.addEventListener('scroll', hide, true);
  window.addEventListener('resize', hide);
})();
