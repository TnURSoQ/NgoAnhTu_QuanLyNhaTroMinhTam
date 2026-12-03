(() => {
  const form=document.querySelector('#bulkRecords');
  if(!form) return;
  const boxes=[...document.querySelectorAll('[data-bulk-id]')];
  const master=form.querySelector('[data-bulk-all]');
  const count=form.querySelector('[data-bulk-count]');
  function update() {
    const selected=new Set(boxes.filter(b=>b.checked).map(b=>b.value));
    const all=new Set(boxes.map(b=>b.value));
    count.textContent=`Đã chọn ${selected.size} bản ghi`;
    master.checked=all.size>0 && selected.size===all.size;
    master.indeterminate=selected.size>0 && selected.size<all.size;
  }
  boxes.forEach(box=>box.addEventListener('change',()=>{
    boxes.filter(b=>b.value===box.value).forEach(b=>b.checked=box.checked);
    update();
  }));
  master.addEventListener('change',()=>{boxes.forEach(b=>b.checked=master.checked);update();});
  form.addEventListener('submit',event=>{
    if(!boxes.some(b=>b.checked)) {event.preventDefault();count.textContent='Hãy chọn ít nhất một bản ghi.';}
  });
  update();
})();
