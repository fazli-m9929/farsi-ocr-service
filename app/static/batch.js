'use strict';
const form = document.getElementById('batch');
const picker = form.elements.files;
const drop = document.getElementById('drop');
const statusText = document.getElementById('status');

const downloadLink = document.getElementById('batch-download');

const jsonLink = document.getElementById('batch-json');

function clearDownload() {
  for (const link of [downloadLink, jsonLink]) {
    if (link.hasAttribute('href')) URL.revokeObjectURL(link.href);
    link.removeAttribute('href');
    link.hidden = true;
  }
}

function showPages() {
  clearDownload();
  clearPreview();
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
  clearDownload();
  clearPreview();
  const body = new FormData(form);
  body.set('include_json', 'true');
  for (const control of form.elements) control.disabled = true;
  statusText.textContent = 'در حال پردازش تصاویر…';
  statusText.classList.add('busy');
  try {
    const {summary, archive, jsonArchive} = await processBatch(form.action, body, document.getElementById('pages'), undefined, previewPage);
    statusText.textContent = summary;
    if (jsonArchive) {
      jsonLink.href = URL.createObjectURL(jsonArchive);
      jsonLink.hidden = false;
    }
    if (archive) {
      downloadLink.href = URL.createObjectURL(archive);
      downloadLink.hidden = false;
    }
  } catch (error) {
    statusText.textContent = 'خطا در پردازش تصاویر — ' + error.message;
  } finally {
    statusText.classList.remove('busy');
    for (const control of form.elements) control.disabled = false;
  }
};

const preview = document.getElementById('preview');
const viewer = document.getElementById('batch-viewer');
const regionText = document.getElementById('region-text');
const feedback = document.getElementById('copy-status');
let previewUrl, previewRequest;

function clearPreview() {
  previewRequest?.abort();
  document.getElementById('pages-control').hidden = true;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  viewer.replaceChildren();
  preview.hidden = true;
  regionText.textContent = '';
  feedback.textContent = '';
}

async function previewPage(file, result, settings, page = 1) {
  clearPreview();
  const controller = new AbortController();
  previewRequest = controller;
  let image = file;
  if (isPdf(file)) {
    preview.hidden = false;
    document.getElementById('preview-name').textContent = file.name;
    feedback.textContent = 'در حال پردازش صفحه…';
    const input = document.getElementById('page');
    try {
      const rendered = await fetchPdfPage('../../api/v1/pdf/page', file, page, controller.signal);
      if (controller.signal.aborted) return;
      image = rendered.image;
      input.value = page;
      input.max = rendered.count;
      document.getElementById('page-count').textContent = ' از ' + rendered.count.toLocaleString('fa');
      document.getElementById('pages-control').hidden = false;
      input.onchange = () => { if (input.reportValidity()) previewPage(file, null, settings, Number(input.value)); };
      const body = new FormData();
      body.append('file', image, 'page.png');
      for (const key of ['model','orientation']) body.append(key, settings.get(key));
      const response = await fetch('../../api/v1/ocr', {method:'POST', body, signal:controller.signal});
      if (!response.ok) throw Error(String(response.status));
      result = await response.json();
      if (controller.signal.aborted) return;
      feedback.textContent = '';
    } catch (error) {
      if (!controller.signal.aborted) feedback.textContent = 'خطا در نمایش صفحه — ' + error.message;
      return;
    }
  }
  const url = URL.createObjectURL(image);
  previewUrl = url;
  preview.hidden = false;
  document.getElementById('preview-name').textContent = file.name;
  const source = new Image();
  try {
    await new Promise((resolve, reject) => {
      source.onload = resolve;
      source.onerror = reject;
      source.src = url;
    });
  } catch {
    if (previewUrl === url) feedback.textContent = 'مرورگر نتوانست تصویر را نمایش دهد';
    return;
  }
  if (previewUrl !== url) return;
  const w = source.naturalWidth, h = source.naturalHeight;
  const swapped = ['90', '270'].includes(result.orientation);
  viewer.setAttribute('viewBox', swapped ? `0 0 ${h} ${w}` : `0 0 ${w} ${h}`);
  const svg = name => document.createElementNS('http://www.w3.org/2000/svg', name);
  const photo = svg('image');
  photo.setAttribute('href', url);
  photo.setAttribute('width', w);
  photo.setAttribute('height', h);
  const transforms = {'90': `translate(0 ${w}) rotate(-90)`, '180': `translate(${w} ${h}) rotate(180)`, '270': `translate(${h} 0) rotate(90)`};
  if (transforms[result.orientation]) photo.setAttribute('transform', transforms[result.orientation]);
  viewer.append(photo);
  if (!result.data.length) regionText.textContent = 'متنی شناسایی نشد';
  let active;
  const group = document.createDocumentFragment();
  for (const [index, {poly, text}] of result.data.entries()) {
    const box = svg('polygon');
    box.setAttribute('points', poly.map(point => point.join(',')).join(' '));
    box.setAttribute('tabindex', '0');
    box.setAttribute('role', 'button');
    box.setAttribute('aria-label', 'کپی: ' + text);
    function select() {
      active?.classList.remove('active');
      active = box;
      box.classList.add('active');
      regionText.textContent = text;
      feedback.textContent = '';
    }
    async function copy() {
      select();
      try {
        await navigator.clipboard.writeText(text);
        if (active === box && previewUrl === url) feedback.textContent = 'متن کپی شد';
      } catch {
        if (active === box && previewUrl === url) feedback.textContent = 'متن را انتخاب و کپی کنید';
      }
    }
    box.onpointerenter = box.onfocus = select;
    box.onclick = copy;
    box.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        copy();
      }
    };
    group.append(box);
    if ((index + 1) % 128 === 0) {
      viewer.append(group);
      await new Promise(resolve => setTimeout(resolve, 0));
      if (previewUrl !== url) return;
    }
  }
  viewer.append(group);
}
