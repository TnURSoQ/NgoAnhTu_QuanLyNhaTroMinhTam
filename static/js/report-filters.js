(() => {
  const range=document.getElementById('reportRange');
  if(!range) return;
  const show=()=>{
    document.querySelectorAll('[data-range-date]').forEach(node=>node.hidden=range.value!=='custom');
    ['reportYear','reportMonth'].forEach(id=>{
      const field=document.getElementById(id);
      if(field) field.closest('.report-filter-field').hidden=!['period',''].includes(range.value);
    });
  };
  range.addEventListener('change',show);
  show();
})();
