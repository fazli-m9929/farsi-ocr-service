'use strict';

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
  let successes = 0;
  let completed = false;
  function handle(line) {
    const event = JSON.parse(line);
    if ('number' in event) {
      const {file, item, state} = items[event.number - 1];
      if (onPreview && event.result) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = file.name;
        button.onclick = () => onPreview(file, event.result);
        item.replaceChildren(button, state);
      }
      state.textContent = event.error === null
        ? ' ✓ انجام شد' : ' ✗ ناموفق — ' + event.error;
      if (event.error === null) successes++;
    } else if ('archive' in event) {
      if (event.archive) {
        const bytes = Uint8Array.from(atob(event.archive), char => char.charCodeAt(0));
        archive = new Blob([bytes], {type: 'application/zip'});
      }
      completed = true;
    }
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  while (true) {
    const {value, done} = await reader.read();
    if (signal?.aborted) throw signal.reason;
    if (done) break;
    const lines = (pending + value).split('\n');
    pending = lines.pop();
    for (const line of lines) handle(line);
  }
  if (!completed) throw Error('ارتباط با سرویس قطع شد');
  const summary = successes.toLocaleString('fa') + ' موفق، ' +
    (items.length - successes).toLocaleString('fa') + ' ناموفق';
  return {summary, archive};
}
