(() => {
'use strict';

const relay = window.EmoiRelay;

async function open(u) {
 const {root, header, create: el} = u;
 root.className = 'ep-view ep-list-screen';
 root.append(header);
 const scroll = el('div', 'ep-list-scroll');
 const panel = el('section', 'ep-space-card');
 const status = el('p', 'ep-space-status');
 status.setAttribute('role', 'status');
 status.setAttribute('aria-live', 'polite');
 const person = el('select');
 person.setAttribute('aria-label', '联系人权限');
 const lead = el('label', '', '联系人');
 lead.append(person);
 const entries = el('section', 'form-stack');
 const events = el('details', 'ep-space-card');
 const history = el('div', 'ep-native-list');
 events.append(el('summary', '', '权限变更与执行记录'), history);
 panel.append(lead, status, entries);
 scroll.append(panel, events);
 root.append(scroll);
 let version = 0;

 function populate(select, values) {
  select.replaceChildren(...values.map(([value, name]) => new Option(name, value)));
 }
 function policyForm(path, row, token) {
  const form = el('form', 'form-stack');
  const select = el('select');
  select.setAttribute('aria-label', `${row.label} · ${row.action}`);
  populate(select, [['inherit', '沿用原设置'], ['deny', '拒绝'], ['allow', '允许']]);
  select.value = row.effect;
  const duration = el('select');
  duration.setAttribute('aria-label', `${row.label} · ${row.action} · 授权时长`);
  populate(duration, [['', '持续有效'], ['3600', '1 小时'], ['86400', '1 天'], ['604800', '7 天']]);
  duration.hidden = row.effect !== 'allow';
  select.onchange = () => { duration.hidden = select.value !== 'allow'; };
  const title = el('strong', '', `${row.label} · ${row.action}`);
  const save = el('button', 'soft-button', '保存权限');
  save.type = 'submit';
  form.append(title, select, duration);
  if (row.expires_at) {
   form.append(el('p', 'ep-help', row.expired ? '临时授权已到期，目前拒绝执行'
    : '到期时间 ' + new Date(row.expires_at * 1000).toLocaleString('zh-CN')));
  }
  form.append(save);
  form.onsubmit = async event => {
   event.preventDefault();
   save.disabled = true;
   try {
    await relay.json(`${path}/${row.feature}/${row.operation}`, 'PUT', {
     effect:select.value, valid_for:select.value === 'allow' && duration.value ? Number(duration.value) : null,
     revision:row.revision,
    });
    if (token === version) await refresh('已保存');
   } catch (error) {
    if (token === version) status.textContent = error.message;
    save.disabled = false;
   }
  };
  return form;
 }
 async function refresh(success = '') {
  const token = ++version;
  entries.replaceChildren();
  history.replaceChildren();
  if (!person.value) return;
  status.textContent = '正在读取权限…';
  const path = '/emoi/v2/contacts/' + encodeURIComponent(person.value) + '/capabilities';
  try {
   const [policy, audit] = await Promise.all([relay.request(path),relay.request(path + '/audit')]);
   if (token !== version) return;
   entries.append(...policy.entries.map(row => policyForm(path, row, token)));
   const labels = new Map(policy.entries.map(row => [row.feature + '/' + row.operation, row.label + ' · ' + row.action]));
   if (!audit.events.length) history.append(el('p', 'ep-help', '暂无记录'));
   for (const item of audit.events) {
    const decision = {allow:'允许',deny:'拒绝',change:'权限变更'}[item.decision];
    const operation = labels.get(item.feature + '/' + item.operation);
    history.append(el('p', 'ep-native-text', `${new Date(item.occurred_at * 1000).toLocaleString('zh-CN')} · ${operation} · ${decision}`));
   }
   status.textContent = success;
  } catch (error) {
   if (token === version) status.textContent = error.message;
  }
 }
 person.onchange = () => void refresh();
 try {
  const data = await relay.request('/emoi/v2/contacts');
  populate(person, data.contacts.map(contact => [contact.id, contact.name]));
  if (data.contacts.length) await refresh();
  else status.textContent = '添加联系人后可设置能力权限。';
 } catch (error) {
  status.textContent = error.message;
 }
}
window.EmoiCapabilities = {open};
})();
