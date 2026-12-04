'use strict';

const token = location.hash.slice(1);
const list = document.querySelector('#client-list');
const statusLine = document.querySelector('#client-status');
const feedback = { interested: 'علاقه دارم', not_interested: 'علاقه ندارم', viewing_requested: 'درخواست بازدید' };
const format = new Intl.NumberFormat('fa-IR');
const date = new Intl.DateTimeFormat('fa-IR', { timeZone: 'Asia/Tehran', dateStyle: 'medium', timeStyle: 'short' });

function item(tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function action(label, payload, selected = false) {
  const button = item('button', label);
  button.type = 'button';
  button.className = selected ? 'primary-button' : 'outline-button';
  button.disabled = selected;
  button.addEventListener('click', () => load(payload));
  return button;
}

function render(data) {
  list.replaceChildren();
  if (!data.listings.length) list.append(item('p', 'فایل قابل‌نمایشی در این فهرست نیست.'));
  for (const listing of data.listings) {
    const card = item('section', '');
    card.className = 'panel';
    const money = (value) => value === null ? 'نامشخص' : `${format.format(value)} تومان`;
    card.append(item('h2', listing.title), item('p', listing.neighborhood), item('p', listing.deal_type === 'rent'
      ? `ودیعه: ${money(listing.deposit)} · اجارهٔ ماهانه: ${money(listing.rent)}`
      : `قیمت: ${money(listing.price)}`));
    const choices = item('div', '');
    choices.className = 'lead-row';
    for (const [value, label] of Object.entries(feedback)) {
      choices.append(action(label, { action: value, listing_id: listing.id }, listing.feedback === value));
    }
    card.append(choices);
    for (const viewing of data.viewings.filter((entry) => entry.listing_id === listing.id)) {
      const slot = item('div', '');
      slot.className = 'lead-row';
      const confirmed = viewing.status === 'confirmed' && !viewing.reschedule_requested;
      const target = { viewing_id: viewing.id, revision: viewing.revision };
      slot.append(item('p', `بازدید: ${date.format(new Date(viewing.starts_at))}`),
        action(confirmed ? 'تأیید شده' : 'تأیید زمان', { ...target, action: 'confirm' }, confirmed),
        action(viewing.reschedule_requested ? 'درخواست ثبت شده' : 'درخواست زمان دیگر',
          { ...target, action: 'request_reschedule' }, viewing.reschedule_requested));
      card.append(slot);
    }
    list.append(card);
  }
}

let busy = false;
async function load(payload) {
  if (busy) return;
  busy = true;
  try {
    const response = await fetch('/v1/client-shortlist', {
      method: payload ? 'POST' : 'GET', cache: 'no-store', credentials: 'omit',
      headers: { 'Content-Type': 'application/json', 'X-Shortlist-Token': token },
      body: payload ? JSON.stringify(payload) : undefined,
    });
    if (response.status === 404) {
      list.replaceChildren();
      statusLine.textContent = 'این پیوند در دسترس نیست یا منقضی شده است.';
      return;
    }
    if (!response.ok) throw new Error('request failed');
    const data = await response.json();
    render(data);
    statusLine.textContent = payload ? 'انتخاب شما ثبت شد.' : `مهلت دسترسی: ${date.format(new Date(data.expires_at))}`;
  } catch {
    statusLine.textContent = 'درخواست انجام نشد. صفحه را تازه‌سازی کنید و دوباره تلاش کنید.';
  } finally {
    busy = false;
  }
}

if (token) load();
else statusLine.textContent = 'پیوند خصوصی کامل نیست.';
