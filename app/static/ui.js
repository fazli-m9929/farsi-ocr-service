'use strict';
const $ = id => document.getElementById(id);
const svg = $('viewer');
let result, url, request, width = 1, height = 1, zoom = 1, x = 0, y = 0, drag;
let entries = [];
function theme(value) {
  document.documentElement.dataset.theme = value;
  $('theme').textContent = value === 'dark' ? 'پوستهٔ روشن' : 'پوستهٔ تیره';
}
theme(localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
$('theme').onclick = () => {
  theme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  localStorage.setItem('theme', document.documentElement.dataset.theme);
};
function view() {
  svg.setAttribute('viewBox', [x,y,width/zoom,height/zoom].join(' '));
  $('scale').value = Math.round(zoom*100)+'%';
}
function fit() { x = y = 0; zoom = 1; view(); }
function magnify(factor) {
  const next = Math.max(0.25, Math.min(12, zoom*factor));
  x += width*(1/zoom-1/next)/2;
  y += height*(1/zoom-1/next)/2;
  zoom = next; view();
}
$('fit').onclick = fit;
$('plus').onclick = () => magnify(1.25);
$('minus').onclick = () => magnify(0.8);
svg.onpointerdown = e => {
  if (e.target.tagName === 'polygon') return;
  drag = [e.clientX,e.clientY,x,y,svg.getScreenCTM().a];
  svg.setPointerCapture(e.pointerId);
};
svg.onpointermove = e => {
  if (!drag) return;
  x = drag[2]-(e.clientX-drag[0])/drag[4];
  y = drag[3]-(e.clientY-drag[1])/drag[4]; view();
};
svg.onlostpointercapture = () => { drag = null; };
$('visibility').onclick = () => {
  const visible = $('visibility').getAttribute('aria-pressed') !== 'true';
  $('regions').style.display = visible ? '' : 'none';
  $('visibility').setAttribute('aria-pressed', visible);
};
function status(message, busy=false) {
  $('status').textContent = message;
  $('status').classList.toggle('busy', busy);
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); status('متن کپی شد'); }
  catch { status('کپی انجام نشد؛ متن را انتخاب و کپی کنید'); }
}
function select(entry) {
  for (const item of entries) {
    item.row.classList.toggle('active', item === entry);
    item.polygon.classList.toggle('active', item === entry);
  }
}
function render(data) {
  const items = data.map(d => {
    const ys = d.poly.map(p => p[1]);
    return {d, top:Math.min(...ys), bottom:Math.max(...ys), right:Math.max(...d.poly.map(p => p[0]))};
  }).sort((a,b) => a.top-b.top);
  const lines = [];
  for (const item of items) {
    let line = lines.at(-1);
    if (!line || item.top >= (line[0].top+line[0].bottom)/2) lines.push(line=[]);
    line.push(item);
  }
  for (const {d} of lines.flatMap(line => line.sort((a,b) => b.right-a.right))) {
    const polygon = document.createElementNS(svg.namespaceURI,'polygon');
    polygon.setAttribute('points',d.poly.map(p => p.join(',')).join(' '));
    $('regions').append(polygon);
    const row = document.createElement('div'), input = document.createElement('textarea');
    const button = document.createElement('button');
    row.className = 'row'; input.value = d.text; input.rows = 2;
    input.setAttribute('aria-label','متن بخش '+(entries.length+1));
    button.textContent = 'کپی'; button.onclick = () => copy(input.value);
    row.append(input,button); $('rows').append(row);
    const entry = {row,input,polygon,d}; entries.push(entry);
    row.onfocusin = row.onclick = () => select(entry);
    polygon.onclick = () => { input.focus(); input.scrollIntoView({block:'nearest'}); };
  }
}
let displayedAngle = '0';
let requestedAngle = 'auto';
const autoRotate = $('auto-rotate');
const autoRotateEnabled = () => autoRotate.getAttribute('aria-pressed') === 'true';
autoRotate.onclick = () => {
  autoRotate.setAttribute('aria-pressed', String(!autoRotateEnabled()));
  requestedAngle = autoRotateEnabled() ? 'auto' : '0';
  upload(currentFile, requestedAngle);
};
$('rotate').onclick = event => {
  const button = event.target.closest('button[data-clockwise]');
  if (!button) return;
  autoRotate.setAttribute('aria-pressed', 'false');
  requestedAngle = String((Number(displayedAngle) - Number(button.dataset.clockwise) + 360) % 360);
  upload(currentFile, requestedAngle);
};
function orient(w,h,angle) {
  const swap = ['90','270'].includes(angle);
  displayedAngle = angle;
  width = swap ? h : w; height = swap ? w : h;
  const transforms = {'90':'translate(0 '+w+') rotate(-90)','270':'translate('+h+' 0) rotate(90)','180':'translate('+w+' '+h+') rotate(180)'};
  const image = $('photo');
  image.setAttribute('width',w); image.setAttribute('height',h);
  image.setAttribute('transform',transforms[angle] || '');
  image.setAttribute('href',url); $('empty').hidden = true; $('rotate').disabled = false; fit();
}
function exportsEnabled(enabled) {
  for (const id of ['copy','txt','json']) $(id).disabled = !enabled;
}
exportsEnabled(false);
let currentFile;
$('engine').onchange = () => upload(currentFile, requestedAngle);
async function upload(file, angle = autoRotateEnabled() ? 'auto' : '0') {
  if (!file) return;
  currentFile = file;
  request?.abort();
  requestedAngle = angle; $('rotate').disabled = true;
  const controller = new AbortController(); request = controller;
  $('photo').removeAttribute('href'); $('empty').hidden = false;
  if (url) URL.revokeObjectURL(url);
  url = URL.createObjectURL(file);
  result = null; entries = []; $('rows').replaceChildren(); $('regions').replaceChildren();
  exportsEnabled(false); $('filename').textContent = file.name; $('count').textContent = '';
  status('در حال پردازش تصویر…',true);
  const img = new Image(); img.src = url;
  try {
    await img.decode(); if (controller.signal.aborted) return;
    orient(img.naturalWidth,img.naturalHeight,angle === 'auto' ? '0' : angle);
    const body = new FormData(); body.append('file',file);
    body.append('orientation', angle);
    body.append('model', $('engine').elements.model.value);
    const response = await fetch('../api/v1/ocr',{method:'POST',body,signal:controller.signal});
    if (!response.ok) throw Error(response.status === 503 ? 'سرویس مشغول است؛ دوباره تلاش کنید' : 'خطا در پردازش تصویر ('+response.status+')');
    const payload = await response.json(); if (controller.signal.aborted) return;
    orient(img.naturalWidth,img.naturalHeight,payload.orientation);
    render(payload.data); result = payload; exportsEnabled(true);
    $('count').textContent = entries.length.toLocaleString('fa')+' بخش شناسایی شد';
    status('پردازش با موفقیت انجام شد');
  } catch (error) {
    if (!controller.signal.aborted) status(error.message.includes('پردازش') || error.message.includes('سرویس') ? error.message : 'خواندن تصویر یا اتصال به سرویس ممکن نشد');
  }
}
$('file').onchange = e => { upload(e.target.files[0]); e.target.value=''; };
$('drop').ondragover = e => { e.preventDefault(); $('drop').classList.add('over'); };
$('drop').ondragleave = () => $('drop').classList.remove('over');
$('drop').ondrop = e => { e.preventDefault(); $('drop').classList.remove('over'); upload(e.dataTransfer.files[0]); };
const allText = () => entries.map(item => item.input.value).join('\n');
$('copy').onclick = () => copy(allText());
function download(ext,content,type) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([content],{type})); link.download = 'ocr.'+ext;
  link.click(); setTimeout(() => URL.revokeObjectURL(link.href),1000);
}
$('txt').onclick = () => download('txt',allText(),'text/plain;charset=utf-8');
$('json').onclick = () => {
  const edits = new Map(entries.map(item => [item.d,item.input.value]));
  download('json',JSON.stringify({...result,data:result.data.map(d => ({...d,text:edits.get(d)}))},null,2),'application/json');
};
