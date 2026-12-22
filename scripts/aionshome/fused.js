(() => {
  'use strict';
  const panel = document.querySelector('.emoi-shared');
  if (!panel) return;
  const isJournal = panel.dataset.kind === 'journal';
  const endpoint = '/__emoi/shared/' + panel.dataset.kind;
  const node = (tag, text) => {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    return item;
  };
  const status = node('p');
  status.setAttribute('role', 'status');
  const list = node('div');
  const more = node('button', '加载更多');
  more.hidden = true;
  let offset = 0;
  let generation = 0;
  async function request(suffix, options) {
    const response = await fetch(endpoint + suffix, {cache: 'no-store', ...options});
    if (response.status === 401) throw Error('登录已过期，请从 Émoi 重新进入艺术模式。');
    const result = await response.json();
    if (!response.ok) throw Error(result.detail || '暂时无法打开共享资料');
    return result;
  }
  function render(item) {
    const card = node('article');
    const details = node('details');
    const text = node('p');
    details.append(node('summary', item.title), text);
    let busy = false;
    details.ontoggle = async () => {
      if (!details.open || busy || details.dataset.loaded) return;
      busy = true;
      text.textContent = '正在读取…';
      try {
        text.textContent = (await request('?entry=' + encodeURIComponent(item.id))).content || '暂无正文';
        details.dataset.loaded = 'yes';
      } catch (error) {
        text.textContent = error.message;
      } finally { busy = false; }
    };
    card.append(details);
    return card;
  }
  async function load(reset) {
    const ticket = ++generation;
    const start = reset ? 0 : offset;
    more.disabled = true;
    status.textContent = '正在读取…';
    try {
      const result = await request('?offset=' + start);
      if (ticket !== generation) return;
      if (reset) list.replaceChildren();
      for (const item of result.items) list.append(render(item));
      offset = start + result.items.length;
      more.hidden = !result.more;
      status.textContent = offset ? '' : (isJournal ? '还没有共享手记。' : '共享书架上还没有书。');
    } catch (error) {
      if (ticket === generation) status.textContent = error.message;
    } finally {
      if (ticket === generation) more.disabled = false;
    }
  }
  if (isJournal) {
    const form = node('form');
    const title = node('input');
    const content = node('textarea');
    for (const [field, label, max] of [[title,'手记标题',160],[content,'手记正文',24000]]) {
      field.placeholder = label;
      field.setAttribute('aria-label', label);
      field.required = true;
      field.maxLength = max;
      form.append(field);
    }
    const save = node('button', '保存到共享手记');
    save.type = 'submit';
    form.append(save);
    let draftId;
    form.addEventListener('input', () => { draftId = null; });
    form.onsubmit = async event => {
      event.preventDefault();
      if (save.disabled) return;
      save.disabled = title.disabled = content.disabled = true;
      draftId ||= crypto.randomUUID();
      try {
        await request('', {method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({id:draftId, title:title.value.trim(), content:content.value.trim()})});
        form.reset();
        draftId = null;
        await load(true);
      } catch (error) { status.textContent = error.message; }
      finally { save.disabled = title.disabled = content.disabled = false; }
    };
    panel.append(form);
  }
  more.onclick = () => load(false);
  panel.append(status, list, more);
  panel.addEventListener('toggle', () => { if (panel.open) void load(true); });
  window.addEventListener('pageshow', event => { if (event.persisted && panel.open) void load(true); });
})();
