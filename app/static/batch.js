'use strict';
document.documentElement.dataset.theme = localStorage.getItem('theme') ||
  (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');

const form = document.getElementById('batch');
const picker = form.elements.files;
const drop = document.getElementById('drop');
const statusText = document.getElementById('status');

function showPages() {
  const pages = Array.from(picker.files, file => {
    const item = document.createElement('li');
    item.textContent = file.name;
    return item;
  });
  document.getElementById('pages').replaceChildren(...pages);
  statusText.textContent = '';
}
picker.onchange = showPages;
drop.ondragover = event => { event.preventDefault(); drop.classList.add('over'); };
drop.ondragleave = () => drop.classList.remove('over');
drop.ondrop = event => {
  event.preventDefault();
  drop.classList.remove('over');
  if (picker.disabled) return;
  picker.files = event.dataTransfer.files;
  showPages();
};
form.onsubmit = async event => {
  event.preventDefault();
  const body = new FormData(form);
  body.append('output', 'zip');
  for (const control of form.elements) control.disabled = true;
  statusText.textContent = 'در حال پردازش تصاویر…';
  statusText.classList.add('busy');
  try {
    const response = await fetch(form.action, {method:'POST', body});
    if (!response.ok) {
      const detail = (await response.json().catch(() => ({}))).detail;
      throw Error(typeof detail === 'string' ? detail : String(response.status));
    }
    const link = document.createElement('a');
    link.href = URL.createObjectURL(await response.blob());
    link.download = 'ocr-batch.zip';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    statusText.textContent = 'بستهٔ فایل‌های متنی آماده شد';
  } catch (error) {
    statusText.textContent = 'خطا در پردازش تصاویر — ' + error.message;
  } finally {
    statusText.classList.remove('busy');
    for (const control of form.elements) control.disabled = false;
  }
};
