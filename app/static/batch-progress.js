'use strict';

async function decodeBatchArchive(encoded, signal) {
  const parts = [];
  // Multiples of four keep each slice aligned to a base64 quartet.
  const chunkSize = 128 * 1024;
  for (let start = 0; start < encoded.length; start += chunkSize) {
    if (signal?.aborted) throw signal.reason;
    const chunk = encoded.slice(start, start + chunkSize);
    if (typeof Uint8Array.fromBase64 === 'function') {
      parts.push(Uint8Array.fromBase64(chunk));
    } else {
      const decoded = atob(chunk);
      const bytes = new Uint8Array(decoded.length);
      for (let i = 0; i < bytes.length; i++) bytes[i] = decoded.charCodeAt(i);
      parts.push(bytes);
    }
    if (start + chunkSize < encoded.length) await new Promise(resolve => setTimeout(resolve, 0));
  }
  return new Blob(parts, {type: 'application/zip'});
}

async function processBatch(endpoint, body, list, signal, onPreview) {
  const items = body.getAll('files').map(file => {
    const item = document.createElement('li');
    const state = document.createElement('small');
    state.textContent = ' — در انتظار';
    item.append(file.name, state);
    return {file, item, state};
  });
  list.replaceChildren(...items.map(({item}) => item));
  body.set('output', 'progress');
  if (onPreview) body.set('include_regions', 'true');
  const response = await fetch(endpoint, {method: 'POST', body, signal});
  if (!response.ok) throw Error(String(response.status));

  let archive = null;
  let jsonArchive = null;
  let successes = 0;
  let completed = false;
  async function handle(line) {
    const event = JSON.parse(line);
    if ('number' in event) {
      const {file, item, state} = items[event.number - 1];
      if (onPreview && !event.error && (event.result || isPdf(file))) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = file.name;
        button.onclick = () => onPreview(file, event.result, body);
        item.replaceChildren(button, state);
      }
      state.textContent = event.error === null
        ? ' ✓ انجام شد' : ' ✗ ناموفق — ' + event.error;
      if (event.error === null) successes++;
    } else if ('json_archive' in event) {
      jsonArchive = await decodeBatchArchive(event.json_archive, signal);
    } else if ('archive' in event) {
      if (event.archive) {
        archive = await decodeBatchArchive(event.archive, signal);
      }
      completed = true;
    }
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const fragments = [];
  while (true) {
    const {value, done} = await reader.read();
    if (signal?.aborted) throw signal.reason;
    if (done) break;
    let start = 0;
    for (let end = value.indexOf('\n'); end !== -1; end = value.indexOf('\n', start)) {
      fragments.push(value.slice(start, end));
      const line = fragments.join('');
      fragments.length = 0;
      await handle(line);
      start = end + 1;
    }
    if (start < value.length) fragments.push(value.slice(start));
  }
  if (!completed) throw Error('ارتباط با سرویس قطع شد');
  const summary = successes.toLocaleString('fa') + ' موفق، ' +
    (items.length - successes).toLocaleString('fa') + ' ناموفق';
  return {summary, archive, jsonArchive};
}

function isPdf(file) {
  return file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
}

async function fetchPdfPage(endpoint, file, page, signal) {
  const body = new FormData();
  body.append('file', file);
  body.append('page', page);
  const response = await fetch(endpoint, {method: 'POST', body, signal});
  if (!response.ok) throw Error('خطا در پردازش صفحهٔ PDF (' + response.status + ')');
  return {image: await response.blob(), count: Number(response.headers.get('X-Page-Count'))};
}
