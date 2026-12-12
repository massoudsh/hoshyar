'use strict';

const views = {
  overview: 'نمای کلی',
  followups: 'پیگیری‌ها',
  inbox: 'مکالمات',
  listings: 'فایل‌ها',
  market: 'بازار و قیمت',
  team: 'مشاوران',
  reports: 'گزارش',
};

const state = { tenant: '', key: '', token: '', data: null, demo: false, demoAvailable: false,
  analytics: null, days: 30 };

const $ = (selector) => document.querySelector(selector);
const statusBox = $('#status');

function text(value) {
  return value === null || value === undefined || value === '' ? '—' : String(value);
}

function element(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function setStatus(message, isError = false) {
  statusBox.textContent = message;
  statusBox.classList.toggle('error', isError);
}

function number(value, suffix = '') {
  return value === null || value === undefined ? '—' : `${new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 1 }).format(value)}${suffix}`;
}

function percent(value) {
  return value === null || value === undefined ? '—' : `${number(value * 100)}٪`;
}

function amount(value) {
  return `${number(value)} تومان`;
}

function budgetLabel(intent) {
  if (intent.purpose === 'rent') {
    const deposit = intent.deposit ? `رهن تا ${amount(intent.deposit)}` : 'رهن نامشخص';
    const rent = intent.rent ? `اجاره تا ${amount(intent.rent)}` : 'اجاره نامشخص';
    return `${deposit} · ${rent}`;
  }
  return `بودجه: ${intent.price ? amount(intent.price) : 'نامشخص'}`;
}

function listingLabel(listing) {
  if (listing.deal_type === 'rent') {
    const parts = [];
    if (listing.deposit) parts.push(`رهن ${amount(listing.deposit)}`);
    if (listing.rent) parts.push(`اجاره ${amount(listing.rent)}`);
    return parts.length ? parts.join(' · ') : 'بدون مبلغ';
  }
  return listing.price ? amount(listing.price) : 'بدون مبلغ';
}

async function api(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', ...(state.token ? { 'X-Session-Token': state.token } : { 'X-API-Key': state.key }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let payload = {};
  try {
    payload = await response.json();
  } catch {
    throw new Error(`پاسخ نامعتبر از سرور (${response.status})`);
  }
  if (!response.ok) throw new Error(payload.error || `درخواست ناموفق (${response.status})`);
  return payload;
}

async function loadWorkspace() {
  const [data, workflows, analytics] = await Promise.all([
    api('GET', `${officePath()}/workspace`),
    api('GET', `${officePath()}/workflows`),
    api('GET', `${officePath()}/analytics?days=${state.days}`),
  ]);
  data.workflows = workflows;
  state.analytics = analytics;
  state.data = data;
  $('#office-name').textContent = data.tenant.name;
  $('#connection-panel').hidden = true;
  $('#workspace').hidden = false;
  $('#refresh').disabled = false;
  $('#disconnect').hidden = false;
  $('#range-control').hidden = false;
  const viewer = data.viewer;
  const isManager = !viewer || viewer.role === 'manager';
  $('#viewer-badge').textContent = state.demo
    ? 'دفتر نمایشی: داده‌های نمونه؛ برای دفتر واقعی از دکمهٔ قطع اتصال خارج شوید.'
    : isManager
      ? 'نمای مدیر: همه مشتریان و فایل‌های دفتر'
      : `نمای مشاور: ${viewer.name} — فقط مشتریان خودتان`;
  document.querySelectorAll('.nav-item[data-view="team"]').forEach((item) => { item.hidden = !isManager; });
  document.querySelectorAll('#listing-form, #agent-form-wrap, #channel-panel, #pre-market-panel, #search-listings-panel').forEach((node) => { node.hidden = !isManager; });
  $('#office-meta').textContent = `${number(data.leads.length)} مشتری · ${number(data.listings.length)} فایل`;
  if (!isManager && !views[currentView()]) showView('followups');
  setStatus(state.demo
    ? 'دفتر نمایشی باز شد؛ همهٔ داده‌ها نمونه و ساختگی است.'
    : 'دفتر متصل است. اطلاعات این صفحه از سرور خوانده شده است.');
  render();
}

function empty(message) {
  const node = element('p', 'empty', message);
  return node;
}

function render() {
  renderFollowups();
  renderPlaybook();
  renderReminders();
  renderStats();
  renderRisks();
  renderCold();
  renderLeads();
  renderListings();
  renderPreMarket();
  renderOffers();
  renderQueue();
  renderCompareOptions();
  renderSavedSearches();
  renderTrend();
  renderSuspicious();
  renderAgents();
  renderPerformance();
  renderReport();
  renderSourceHealth();
  renderNeighborhoodInsights();
  renderStale();
  renderCharts();
  renderBadges();
}

const CHANNEL_LABELS = { divar: 'دیوار', sheypoor: 'شیپور', telegram: 'تلگرام', whatsapp: 'واتساپ',
  instagram: 'اینستاگرام', sms: 'پیامک', manual: 'دستی' };
const STAGE_LABELS = { inquiry: 'تماس تازه', replied: 'پاسخ داده شد', viewing: 'بازدید',
  offer: 'پیشنهاد', closed: 'معاملهٔ بسته' };
const PURPOSE_LABELS = { buy: 'خرید', rent: 'رهن و اجاره', sell: 'فروش', unknown: 'نامشخص' };

function shortDate(value) {
  const date = new Date(`${value}T00:00:00Z`);
  return new Intl.DateTimeFormat('fa-IR', { month: 'numeric', day: 'numeric' }).format(date);
}

function renderCharts() {
  const analytics = state.analytics;
  if (!analytics || typeof Charts === 'undefined') return;
  const labels = analytics.series.map((point) => shortDate(point.date));
  Charts.lineChart($('#chart-activity'), {
    labels,
    series: [
      { name: 'پیام ورودی', color: '#0d7d76', values: analytics.series.map((point) => point.inbound) },
      { name: 'پاسخ ثبت‌شده', color: '#c95048', values: analytics.series.map((point) => point.replies) },
    ],
    format: (value) => number(Math.round(value)),
    summary: `پیام ورودی و پاسخ در ${analytics.days} روز گذشته`,
  });
  Charts.donutChart($('#chart-channels'), {
    items: analytics.channels.map((row, index) => ({
      label: CHANNEL_LABELS[row.channel] || row.channel, value: row.leads, color: Charts.colors[index % Charts.colors.length],
    })),
    centerValue: number(analytics.totals.leads), centerLabel: 'مشتری',
    summary: 'سهم هر کانال از مشتریان تازه',
  });
  Charts.funnelChart($('#chart-funnel'), {
    stages: analytics.funnel.map((stage) => ({ label: STAGE_LABELS[stage.stage] || stage.stage, value: stage.count })),
    summary: 'قیف از تماس تازه تا معاملهٔ بسته‌شده',
  });
  Charts.barChart($('#chart-response'), {
    items: analytics.response.buckets.map((bucket) => ({ label: bucket.label, value: bucket.count })),
    summary: 'توزیع سرعت پاسخ مشاوران',
  });
}

function renderBadges() {
  const analytics = state.analytics;
  const counts = {
    overview: state.data.dashboard.at_risk_leads.length,
    followups: state.data.workflows.playbook.length,
    inbox: state.data.leads.length,
    listings: state.data.listings.length,
    market: analytics ? analytics.inventory.stale : 0,
  };
  for (const [view, count] of Object.entries(counts)) {
    const badge = document.querySelector(`#nav-count-${view}`);
    if (badge) badge.textContent = count ? number(count) : '';
  }
}

function renderReminders() {
  const container = $('#reminder-list');
  container.replaceChildren();
  const reminders = state.data.reminders || [];
  if (!reminders.length) return container.append(empty('بازدیدی برای ۲۴ ساعت آینده برنامه‌ریزی نشده است.'));
  for (const reminder of reminders) {
    const row = element('div', 'lead-row');
    row.append(element('strong', '', reminder.lead_name || 'مشتری'));
    row.append(element('span', 'tag', new Intl.DateTimeFormat('fa-IR', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(reminder.starts_at))));
    row.append(element('span', 'tag', reminder.agent_name ? `مشاور: ${reminder.agent_name}` : 'بدون مشاور'));
    row.append(element('span', 'tag', state.data.listings.find((item) => item.id === reminder.listing_id)?.title || 'فایل'));
    container.append(row);
  }
}

function renderStats() {
  const { dashboard, measurement, leads } = state.data;
  const analytics = state.analytics;
  const container = $('#stats');
  container.replaceChildren();
  const unansweredShare = analytics && analytics.response.answered + analytics.response.unanswered
    ? analytics.response.unanswered / (analytics.response.answered + analytics.response.unanswered) : null;
  const cards = [
    ['مشتری تازه در بازه', analytics ? number(analytics.totals.leads) : '—',
      analytics ? `${number(analytics.totals.converted_leads)} تبدیل‌شده` : ''],
    ['میانهٔ زمان پاسخ', analytics && analytics.response.median_hours !== null ? number(analytics.response.median_hours, ' ساعت') : 'داده‌ای نیست',
      unansweredShare === null ? '' : `${percent(unansweredShare)} بی‌پاسخ`],
    ['در انتظار پاسخ بیش از ۲۴ ساعت', number(dashboard.at_risk_leads.length), `${number(dashboard.unassigned_leads.length)} بدون مشاور`],
    ['فایل فعال', analytics ? number(analytics.inventory.sale + analytics.inventory.rent) : number(state.data.listings.length),
      analytics ? `${number(analytics.inventory.pre_market)} زیرمینی · ${number(analytics.inventory.stale)} قدیمی` : ''],
    ['پیشنهاد زنده', analytics ? number(analytics.totals.open_offers) : number(dashboard.open_offer_count),
      analytics ? `${number(analytics.totals.accepted_offers)} قبول‌شده` : ''],
    ['معاملهٔ در جریان', analytics ? number(analytics.totals.open_deals) : '—',
      analytics ? `${number(analytics.totals.closed_deals)} بسته‌شده` : ''],
    ['نرخ تبدیل', leads.length ? percent(measurement.current.conversion_rate) : 'داده‌ای نیست',
      measurement.baseline ? `خط پایه ${percent(measurement.baseline.conversion_rate)}` : 'خط پایه ثبت نشده'],
    ['بازدید پیش‌رو', number(dashboard.upcoming_viewings), `${number(dashboard.stale_listing_count)} فایل تازه‌نشده`],
  ];
  const series = analytics ? analytics.series : [];
  for (const [label, value, note] of cards) {
    const card = element('article', 'stat-card');
    card.append(element('p', '', label), element('strong', '', value));
    if (note) card.append(element('span', 'stat-note', note));
    if (series.length) Charts.sparkline(card, series.map((point) => point.leads), '#0d7d76');
    container.append(card);
  }
}

const BUCKETS = {
  critical: ['بیش از سه روز', 'critical'],
  overdue: ['بیش از ۲۴ ساعت', 'overdue'],
  unassigned: ['بدون مشاور', ''],
  waiting: ['در انتظار', ''],
};

function renderFollowups() {
  const container = $('#followup-list');
  container.replaceChildren();
  const followups = state.data.followups;
  if (!followups.length) return container.append(empty('مشتری‌ای منتظر پاسخ نیست.'));
  for (const item of followups) {
    const [label, tone] = BUCKETS[item.bucket];
    const row = element('button', 'lead-row lead-button');
    row.type = 'button';
    row.append(element('strong', '', text(item.lead.name || item.lead.contact)));
    row.append(element('span', `tag ${tone}`.trim(), label));
    row.append(element('span', 'tag', `${number(item.waiting_hours, ' ساعت')} انتظار`));
    row.append(element('span', 'tag', item.match_count ? `${number(item.match_count)} فایل قابل‌پیشنهاد` : 'بدون فایل مناسب'));
    row.append(element('span', 'tag', item.owner_name ? `مسئول: ${item.owner_name}` : 'بدون مشاور'));
    row.addEventListener('click', () => {
      const lead = state.data.leads.find((candidate) => candidate.id === item.lead.id);
      if (!lead) return setStatus('این مشتری در نمای فعلی شما نیست.', true);
      showView('inbox');
      renderDetail(lead);
    });
    container.append(row);
  }
}

function currentView() {
  return document.querySelector('.nav-item[data-view].active')?.dataset.view;
}

function renderRisks() {
  const container = $('#risk-list');
  container.replaceChildren();
  const risks = state.data.dashboard.at_risk_leads;
  if (!risks.length) return container.append(empty('هیچ مشتری در انتظاری بیش از ۲۴ ساعت نیست.'));
  for (const lead of risks) {
    const row = element('div', 'lead-row');
    row.append(element('strong', '', text(lead.name || lead.contact)));
    row.append(element('span', 'tag', `وضعیت: ${text(lead.state)}`));
    row.append(element('span', 'tag', lead.assigned_agent_id ? 'مشاور دارد' : 'بدون مشاور'));
    container.append(row);
  }
}

function renderCold() {
  const container = $('#cold-list');
  container.replaceChildren();
  const cold = state.data.dashboard.cold_leads || [];
  if (!cold.length) return container.append(empty('مشتری سردی نیست.'));
  for (const lead of cold) {
    const row = element('div', 'lead-row');
    row.append(element('strong', '', text(lead.name || lead.contact)));
    row.append(element('span', 'tag', `وضعیت: ${text(lead.state)}`));
    const button = element('button', 'outline-button', 'سرد کردن');
    button.type = 'button';
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/leads/${encodeURIComponent(lead.id)}/cold`);
        await loadWorkspace();
        setStatus('مشتری سرد شد.');
      } catch (error) {
        setStatus(`سرد کردن انجام نشد: ${error.message}`, true);
        button.disabled = false;
      }
    });
    row.append(button);
    container.append(row);
  }
}

function filteredLeads() {
  const query = $('#lead-search').value.trim();
  return state.data.leads.filter((lead) =>
    !query || [lead.name, lead.contact, ...lead.messages.map((message) => message.body)]
      .some((value) => (value || '').includes(query)),
  );
}

function renderLeads() {
  const container = $('#lead-list');
  container.replaceChildren();
  const leads = filteredLeads();
  if (!leads.length) return container.append(empty('مشتری‌ای برای نمایش نیست.'));
  for (const lead of leads) {
    const button = element('button', 'lead-row lead-button');
    button.type = 'button';
    button.append(element('strong', '', text(lead.name || lead.contact)));
    button.append(element('span', 'tag', `${lead.messages.length} پیام`));
    button.append(element('span', 'tag', text(lead.intent.purpose)));
    button.addEventListener('click', () => renderDetail(lead));
    container.append(button);
  }
}

function renderDetail(lead) {
  const detail = $('#lead-detail');
  detail.hidden = false;
  detail.replaceChildren();
  const title = element('h2', '', text(lead.name || lead.contact));
  detail.append(title, element('p', '', `تماس: ${text(lead.contact)} · وضعیت: ${text(lead.state)}`));

  const intent = element('p', 'intent');
  intent.textContent = `نیاز: ${text(lead.intent.purpose)} · محله: ${text(lead.intent.neighborhood)} · ${budgetLabel(lead.intent)} · اطمینان قاعده‌محور: ${percent(lead.intent.confidence)}`;
  detail.append(intent);

  const messages = element('div', 'messages');
  for (const message of lead.messages) {
    messages.append(element('p', 'message', `[${text(message.channel)}] ${message.body}`));
  }
  detail.append(messages);

  const form = element('form', 'workspace-form');
  const select = element('select');
  select.name = 'agent_id';
  select.append(new Option('انتخاب مشاور', ''));
  for (const agent of state.data.agents) select.append(new Option(agent.name, agent.id));
  if (lead.assigned_agent_id) select.value = lead.assigned_agent_id;
  const label = element('label', '', 'تخصیص مشاور');
  label.append(select);
  const submit = element('button', 'primary-button', 'ذخیره تخصیص');
  submit.type = 'submit';
  form.append(label, submit);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!select.value) return setStatus('ابتدا یک مشاور انتخاب کنید.', true);
    submit.disabled = true;
    try {
      await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/leads/${encodeURIComponent(lead.id)}/assignment`, { agent_id: select.value });
      await loadWorkspace();
      setStatus('تخصیص ذخیره شد.');
    } catch (error) {
      setStatus(`تخصیص ذخیره نشد: ${error.message}`, true);
    } finally {
      submit.disabled = false;
    }
  });
  if (state.data.viewer && state.data.viewer.role !== 'manager') form.hidden = true;
  detail.append(form);

  const matches = element('div', 'matches');
  matches.append(element('h3', '', 'فایل‌های قابل‌پیشنهاد'));
  const matchList = element('div', '', '');
  matchList.append(empty('در حال خواندن تطبیق‌ها…'));
  matches.append(matchList);
  detail.append(matches);
  loadMatches(lead, matchList);

  const draftBox = element('section', 'draft-box');
  draftBox.append(element('h3', '', 'پیش‌نویس پاسخ'));
  const hint = element('p', 'empty', 'پیش‌نویس از همان چیزی ساخته می‌شود که مشتری گفته است؛ قبل از ارسال ویرایشش کنید.');
  const draftButton = element('button', 'outline-button', 'ساخت پیش‌نویس پاسخ');
  draftButton.type = 'button';
  draftBox.append(hint, draftButton);
  const textarea = element('textarea');
  textarea.rows = 4;
  textarea.hidden = true;
  const sendButton = element('button', 'primary-button', 'ثبت پاسخ در دفتر');
  sendButton.type = 'button';
  sendButton.hidden = true;
  draftButton.addEventListener('click', async () => {
    draftButton.disabled = true;
    try {
      const draft = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/leads/${encodeURIComponent(lead.id)}/draft`);
      textarea.value = draft.text;
      textarea.hidden = false;
      sendButton.hidden = false;
      setStatus('پیش‌نویس آماده است؛ پیش از ثبت ویرایشش کنید.');
    } catch (error) {
      setStatus(`پیش‌نویس ساخته نشد: ${error.message}`, true);
    } finally {
      draftButton.disabled = false;
    }
  });
  sendButton.addEventListener('click', async () => {
    const body = textarea.value.trim();
    if (!body) return setStatus('متن پاسخ خالی است.', true);
    sendButton.disabled = true;
    try {
      const viewer = state.data.viewer;
      await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/messages`, {
        contact: lead.contact, body, channel: 'manual', direction: 'outbound',
        ...(viewer ? { agent_id: viewer.id } : {}),
      });
      await loadWorkspace();
      setStatus('پاسخ در دفتر ثبت شد؛ اقدام بعدی در برنامهٔ پیگیری دیده می‌شود.');
    } catch (error) {
      setStatus(`پاسخ ثبت نشد: ${error.message}`, true);
    } finally {
      sendButton.disabled = false;
    }
  });
  draftBox.append(textarea, sendButton);
  detail.append(draftBox);

  const visitForm = element('form', 'workspace-form');
  const visitSelect = element('select');
  visitSelect.name = 'listing_id';
  visitSelect.append(new Option('فایل مورد بازدید', ''));
  for (const listing of state.data.listings) visitSelect.append(new Option(`${listing.title} — ${listing.neighborhood}`, listing.id));
  const visitTime = element('input');
  visitTime.type = 'datetime-local';
  visitTime.name = 'starts_at';
  visitTime.required = true;
  const visitLabel = element('label', '', 'برنامهٔ بازدید');
  visitLabel.append(visitSelect);
  const timeLabel = element('label', '', 'زمان');
  timeLabel.append(visitTime);
  const visitSubmit = element('button', 'outline-button', 'ثبت بازدید');
  visitSubmit.type = 'submit';
  visitForm.append(visitLabel, timeLabel, visitSubmit);
  visitForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!visitSelect.value || !visitTime.value) return setStatus('فایل و زمان بازدید لازم است.', true);
    visitSubmit.disabled = true;
    try {
      await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/viewings`, {
        lead_id: lead.id, listing_id: visitSelect.value, starts_at: new Date(visitTime.value).toISOString(),
      });
      await loadWorkspace();
      setStatus('بازدید ثبت شد و در یادآوری‌های ۲۴ ساعت آینده دیده می‌شود.');
    } catch (error) {
      setStatus(`بازدید ثبت نشد: ${error.message}`, true);
    } finally {
      visitSubmit.disabled = false;
    }
  });
  detail.append(visitForm);
  renderLeadWorkflows(lead, detail);

  if (!state.data.viewer || state.data.viewer.role === 'manager') {
    const suggestBox = element('section', 'draft-box');
    suggestBox.append(element('h3', '', 'پیشنهاد مشاور'));
    suggestBox.append(element('p', 'empty', 'بر اساس فایل باز هر مشاور، نرخ تبدیل، سرعت پاسخ و سابقهٔ همین محله.'));
    const button = element('button', 'outline-button', 'چه کسی این مشتری را بردارد؟');
    button.type = 'button';
    const results = element('div', '', '');
    button.addEventListener('click', async () => {
      button.disabled = true;
      results.replaceChildren(empty('در حال محاسبه…'));
      try {
        const { suggestions } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/leads/${encodeURIComponent(lead.id)}/suggested-assignee`);
        results.replaceChildren();
        for (const item of suggestions.slice(0, 3)) {
          const row = element('div', 'lead-row');
          row.append(element('strong', '', item.agent.name));
          row.append(element('span', 'tag', `${number(item.open_leads)} مشتری باز`));
          row.append(element('span', 'tag', `تبدیل ${percent(item.conversion_rate)}`));
          row.append(element('span', 'tag', item.response_hours === null ? 'بدون پاسخ ثبت‌شده' : `پاسخ ${number(item.response_hours, ' ساعت')}`));
          if (item.reasons.length) row.append(element('span', 'tag', ASSIGN_REASONS[item.reasons[0]] || item.reasons[0]));
          const assign = element('button', 'outline-button', 'تخصیص');
          assign.type = 'button';
          assign.addEventListener('click', async () => {
            assign.disabled = true;
            try {
              await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/leads/${encodeURIComponent(lead.id)}/assignment`, { agent_id: item.agent.id });
              await loadWorkspace();
              setStatus(`این مشتری به ${item.agent.name} سپرده شد.`);
            } catch (error) {
              setStatus(`تخصیص انجام نشد: ${error.message}`, true);
              assign.disabled = false;
            }
          });
          row.append(assign);
          results.append(row);
        }
      } catch (error) {
        results.replaceChildren(empty(`پیشنهاد خوانده نشد: ${error.message}`));
      } finally {
        button.disabled = false;
      }
    });
    suggestBox.append(button, results);
    detail.append(suggestBox);
  }
}

const REASONS = {
  'price close to the stated budget': 'قیمت نزدیک بودجه',
  'deposit within budget': 'رهن در محدودهٔ بودجه',
  'monthly rent within budget': 'اجاره در محدودهٔ بودجه',
};

async function loadMatches(lead, container) {
  container.replaceChildren();
  try {
    const { matches } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/leads/${encodeURIComponent(lead.id)}/matches`);
    if (!matches.length) {
      container.append(empty(lead.intent.purpose === 'sell'
        ? 'این مشتری فروشنده است؛ تطبیق فایل برای خریدار و اجاره‌نشین انجام می‌شود.'
        : 'فایل متناسبی با نیاز و بودجهٔ این مشتری ثبت نشده است.'));
      return;
    }
    for (const match of matches) {
      const listing = match.listing;
      const row = element('div', 'lead-row');
      row.append(element('strong', '', listing.title));
      row.append(element('span', 'tag', listing.neighborhood));
      row.append(element('span', 'tag', listingLabel(listing)));
      row.append(element('span', 'tag', `${number(listing.bedrooms)} خواب`));
      row.append(element('span', 'tag', `امتیاز ${number(match.score)}`));
      if (match.reasons && match.reasons.length) {
        row.append(element('span', 'tag', REASONS[match.reasons[0]] || match.reasons[0]));
      }
      container.append(row);
    }
  } catch (error) {
    container.append(empty(`تطبیق‌ها خوانده نشد: ${error.message}`));
  }
}

function renderListings() {
  const container = $('#listing-list');
  container.replaceChildren();
  renderNeighborhoods();
  const listings = state.data.listings;
  if (!listings.length) return container.append(empty('فایلی ثبت نشده است.'));
  for (const listing of listings) container.append(listingRow(listing));
}

function listingRow(listing) {
  const row = element('div', 'lead-row');
  row.append(element('strong', '', listing.title));
  row.append(element('span', 'tag', listing.neighborhood));
  row.append(element('span', 'tag', listing.deal_type === 'rent' ? 'رهن و اجاره' : 'فروش'));
  if (listing.market_status === 'pre_market') row.append(element('span', 'tag critical', 'زیرمینی'));
  row.append(element('span', 'tag', listingLabel(listing)));
  row.append(element('span', 'tag', listing.bedrooms ? `${number(listing.bedrooms)} خواب` : 'بدون خواب'));
  if (listing.area) row.append(element('span', 'tag', `${number(listing.area)} متر`));
  if (listing.verified_at) row.append(element('span', 'tag verified', 'تأیید حضوری'));
  else row.append(element('span', 'tag unverified', 'تأییدنشده'));
  if (listing.updated_at) {
    row.append(element('span', 'tag', `آخرین به‌روزرسانی: ${new Intl.DateTimeFormat('fa-IR', { dateStyle: 'medium' }).format(new Date(listing.updated_at))}`));
  }
  const edit = element('button', 'outline-button', 'ویرایش');
  edit.type = 'button';
  edit.addEventListener('click', () => openListingEditor(listing));
  const remove = element('button', 'outline-button', 'حذف');
  remove.type = 'button';
  remove.addEventListener('click', () => deleteListing(listing, remove));
  row.append(edit, remove);
  return row;
}

function openListingEditor(listing) {
  const form = $('#listing-form');
  form.elements.title.value = listing.title;
  form.elements.neighborhood.value = listing.neighborhood;
  form.elements.bedrooms.value = String(Math.min(listing.bedrooms, 5));
  form.elements.deal_type.value = listing.deal_type;
  showDealFields(listing.deal_type);
  form.elements.price.value = listing.price ?? '';
  form.elements.deposit.value = listing.deposit ?? '';
  form.elements.rent.value = listing.rent ?? '';
  form.elements.area.value = listing.area ?? '';
  form.dataset.editing = listing.id;
  form.querySelector('button[type=submit]').textContent = 'ذخیره تغییرات';
  form.scrollIntoView({ block: 'start' });
  setStatus(`ویرایش فایل «${listing.title}»؛ برای انصراف فرم را خالی کنید.`);
}

function resetListingForm(form) {
  form.reset();
  delete form.dataset.editing;
  form.querySelector('button[type=submit]').textContent = 'ثبت فایل';
  showDealFields('sale');
}

async function deleteListing(listing, button) {
  if (!window.confirm(`فایل «${listing.title}» حذف شود؟ این کار برگشت‌پذیر نیست.`)) return;
  button.disabled = true;
  try {
    await api('DELETE', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings/${encodeURIComponent(listing.id)}`);
    await loadWorkspace();
    setStatus('فایل حذف شد.');
  } catch (error) {
    setStatus(`فایل حذف نشد: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
}

async function renderStale() {
  const container = $('#stale-list');
  container.replaceChildren();
  try {
    const { stale } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/stale-listings`);
    if (!stale.length) return container.append(empty('فایل قدیمی‌ای نیست.'));
    for (const item of stale) {
      const row = listingRow(item.listing);
      row.prepend(element('span', 'tag overdue', `${number(item.age_days)} روز بدون به‌روزرسانی`));
      container.append(row);
    }
  } catch (error) {
    container.append(empty(`فهرست فایل‌های قدیمی خوانده نشد: ${error.message}`));
  }
}

function renderNeighborhoods() {
  const names = new Set(state.data.listings.map((listing) => listing.neighborhood));
  $('#neighborhoods').replaceChildren(...[...names].map((name) => new Option(name, name)));
  const select = $('#search-form').elements.lead_id;
  select.replaceChildren(new Option('بدون مشتری', ''));
  for (const lead of state.data.leads) select.append(new Option(lead.name || lead.contact, lead.id));
}

async function renderQueue() {
  const container = $('#review-queue');
  container.replaceChildren();
  try {
    const { queue } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/review-queue`);
    if (!queue.length) return container.append(empty('همهٔ فایل‌ها تازه و تأییدشده‌اند.'));
    for (const item of queue) {
      const row = listingRow(item.listing);
      row.prepend(element('span', 'tag overdue', `${number(item.age_days)} روز`));
      row.append(element('span', 'tag', item.needs.join(' · ')));
      const touch = element('button', 'outline-button', 'هنوز موجود است');
      touch.type = 'button';
      touch.addEventListener('click', () => listingAction(item.listing, 'touch', touch, 'تاریخ تازگی به‌روز شد.'));
      const verify = element('button', 'outline-button', 'تأیید حضوری');
      verify.type = 'button';
      verify.addEventListener('click', () => listingAction(item.listing, 'verify', verify, 'مهر تأیید حضوری ثبت شد.'));
      row.append(touch, verify);
      container.append(row);
    }
  } catch (error) {
    container.append(empty(`صف بازبینی خوانده نشد: ${error.message}`));
  }
}

async function listingAction(listing, action, button, message) {
  button.disabled = true;
  try {
    const viewer = state.data.viewer;
    await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings/${encodeURIComponent(listing.id)}/${action}`,
      action === 'verify' && !viewer ? { agent_id: state.data.agents[0]?.id } : undefined);
    await loadWorkspace();
    setStatus(message);
  } catch (error) {
    setStatus(`انجام نشد: ${error.message}`, true);
    button.disabled = false;
  }
}

function renderOfferOptions() {
  const form = $('#offer-form');
  const listingSelect = form.elements.listing_id;
  const currentListing = listingSelect.value;
  listingSelect.replaceChildren(new Option('انتخاب فایل', ''));
  for (const listing of state.data.listings) {
    listingSelect.append(new Option(`${listing.title} — ${listing.neighborhood} — ${listingLabel(listing)}`, listing.id));
  }
  if (currentListing) listingSelect.value = currentListing;
  const leadSelect = form.elements.lead_id;
  const currentLead = leadSelect.value;
  leadSelect.replaceChildren(new Option('انتخاب خریدار', ''));
  for (const lead of state.data.leads) leadSelect.append(new Option(lead.name || lead.contact, lead.id));
  if (currentLead) leadSelect.value = currentLead;
}

function renderCompareOptions() {
  const select = $('#compare-form').elements.ids;
  select.replaceChildren(...state.data.listings.map((listing) =>
    new Option(`${listing.title} — ${listing.neighborhood} — ${listingLabel(listing)}`, listing.id)));
}

function renderSavedSearches() {
  const container = $('#saved-search-list');
  container.replaceChildren();
  const searches = state.data.saved_searches || [];
  if (!searches.length) return container.append(empty('جست‌وجوی ذخیره‌شده‌ای نیست.'));
  for (const search of searches) {
    const row = element('div', 'lead-row');
    row.append(element('strong', '', search.name));
    row.append(element('span', 'tag', search.deal_type === 'rent' ? 'رهن و اجاره' : 'فروش'));
    if (search.max_price) row.append(element('span', 'tag', `تا ${amount(search.max_price)}`));
    if (search.max_deposit) row.append(element('span', 'tag', `رهن تا ${amount(search.max_deposit)}`));
    if (search.max_rent) row.append(element('span', 'tag', `اجاره تا ${amount(search.max_rent)}`));
    if (search.neighborhood) row.append(element('span', 'tag', search.neighborhood));
    const button = element('button', 'outline-button', 'فایل‌های جور');
    button.type = 'button';
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        const { matches } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/saved-searches/${encodeURIComponent(search.id)}/matches`);
        setStatus(matches.length ? `${number(matches.length)} فایل با این جست‌وجو جور است: ${matches.map((match) => match.listing.title).join('، ')}`
          : 'هیچ فایلی الان با این جست‌وجو جور نیست.');
      } catch (error) {
        setStatus(`جست‌وجو انجام نشد: ${error.message}`, true);
      } finally {
        button.disabled = false;
      }
    });
    row.append(button);
    container.append(row);
  }
}

async function loadTrend(neighborhood) {
  const container = $('#trend-result');
  container.replaceChildren(empty('در حال خواندن روند…'));
  try {
    const query = new URLSearchParams({ months: '6' });
    if (neighborhood) query.set('neighborhood', neighborhood);
    const trend = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/market-trend?${query}`);
    container.replaceChildren();
    if (!trend.points.length) return container.append(empty('برای این محله قیمتی از فایل‌های فروش ثبت نشده است.'));
    Charts.lineChart(container, {
      labels: trend.points.map((point) => shortMonth(point.month)),
      series: [{ name: 'میانگین قیمت فروش', color: '#0d7d76', values: trend.points.map((point) => point.average) }],
      format: (value) => `${number(Math.round(value / 1_000_000))} م`,
      summary: 'روند ماهانهٔ میانگین قیمت فروش',
    });
    for (const point of trend.points) {
      const row = element('div', 'lead-row');
      row.append(element('strong', '', point.month));
      row.append(element('span', 'tag', `میانگین ${amount(point.average)}`));
      row.append(element('span', 'tag', `${number(point.count)} فایل`));
      container.append(row);
    }
    container.append(element('p', '', trend.change_percent === null
      ? 'برای محاسبهٔ تغییر، دست‌کم دو ماه داده لازم است.'
      : `تغییر نسبت به ابتدای بازه: ${number(trend.change_percent)}٪`));
  } catch (error) {
    container.replaceChildren(empty(`روند خوانده نشد: ${error.message}`));
  }
}

function shortMonth(value) {
  const date = new Date(`${value}-01T00:00:00Z`);
  return new Intl.DateTimeFormat('fa-IR', { month: 'long' }).format(date);
}

function renderTrend() {
  if (!$('#trend-result').childElementCount) {
    $('#trend-result').append(element('p', 'empty', 'برای دیدن روند قیمت، دکمهٔ «نمایش روند» را بزنید.'));
  }
}

async function renderSuspicious() {
  const container = $('#suspicious-list');
  container.replaceChildren();
  try {
    const { suspicious } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/suspicious-listings`);
    if (!suspicious.length) return container.append(empty('قیمت مشکوکی پیدا نشد.'));
    for (const finding of suspicious) {
      const row = element('div', 'lead-row');
      row.append(element('strong', '', finding.listing.title));
      row.append(element('span', 'tag overdue', finding.reason === 'sale price below its own deposit'
        ? 'قیمت فروش از رهن کمتر است' : `حدود ${number(finding.discount_percent)}٪ زیر هم‌محله‌ای‌ها`));
      row.append(element('span', 'tag', listingLabel(finding.listing)));
      if (finding.market_average) row.append(element('span', 'tag', `میانگین محله: ${amount(finding.market_average)}`));
      container.append(row);
    }
  } catch (error) {
    container.append(empty(`بررسی قیمت انجام نشد: ${error.message}`));
  }
}

async function renderSourceHealth() {
  const container = $('#source-health');
  container.replaceChildren();
  try {
    const { channels } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/source-health`);
    if (!channels.length) return container.append(empty('هنوز پیامی از کانال‌ها نرسیده است.'));
    Charts.barChart($('#chart-sources'), {
      items: channels.map((row) => ({ label: CHANNEL_LABELS[row.channel] || row.channel, value: row.leads })),
      format: (value) => `${number(value)} مشتری`,
      summary: 'تعداد مشتری هر کانال',
    });
    for (const row of channels) {
      const line = element('div', 'lead-row');
      line.append(element('strong', '', CHANNEL_LABELS[row.channel] || row.channel));
      line.append(element('span', 'tag', `${number(row.leads)} مشتری`));
      line.append(element('span', 'tag', `${percent(row.unanswered_rate)} بی‌پاسخ`));
      line.append(element('span', 'tag', `تبدیل ${percent(row.conversion_rate)}`));
      container.append(line);
    }
  } catch (error) {
    container.append(empty(`سلامت کانال‌ها خوانده نشد: ${error.message}`));
  }
}

function showDealFields(dealType) {
  document.querySelectorAll('#listing-form [data-deal]').forEach((label) => {
    const active = label.dataset.deal === dealType;
    label.hidden = !active;
    if (!active) label.querySelector('input').value = '';
  });
}

// Accepts "750000000", "750,000,000" and "۷۵۰ میلیون"; an empty field returns null.
function parseAmount(raw) {
  const value = raw.trim().replace(/[\u0660-\u0669\u06f0-\u06f9]/g, (digit) => String(digit.charCodeAt(0) & 15));
  if (!value) return null;
  const match = value.replace(/[,٬\s]/g, '').match(/^(\d+(?:\.\d+)?)(میلیارد|میلیون|هزار)?$/);
  if (!match) throw new Error('مبلغ را فقط با رقم بنویسید، مثلاً ۷۵۰ میلیون');
  const unit = { 'میلیارد': 1e9, 'میلیون': 1e6, 'هزار': 1e3 }[match[2]] || 1;
  const amount = Math.round(Number(match[1]) * unit);
  if (!Number.isFinite(amount) || amount <= 0) throw new Error('مبلغ باید بزرگ‌تر از صفر باشد');
  return amount;
}

function performanceQuery() {
  const days = $('#performance-form').elements.period.value;
  if (days === 'all') return '';
  const since = new Date(Date.now() - Number(days) * 86400000).toISOString();
  return `?since=${encodeURIComponent(since)}`;
}

async function renderPerformance() {
  const container = $('#performance-report');
  container.replaceChildren();
  container.append(empty('در حال خواندن گزارش…'));
  try {
    const report = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/performance${performanceQuery()}`);
    container.replaceChildren();
    const office = report.office;
    container.append(element('p', '', office.replies
      ? `مجموع دفتر: ${number(office.response_hours, ' ساعت')} میانگین پاسخ در ${number(office.replies)} پاسخ`
      : 'در این بازه پاسخی ثبت نشده است.'));
    const measured = report.agents.filter((row) => row.response_hours !== null);
    if (measured.length) {
      Charts.barChart($('#chart-performance'), {
        items: measured.map((row) => ({ label: row.agent.name, value: row.response_hours })),
        format: (value) => number(value, ' ساعت'),
        summary: 'میانگین زمان پاسخ هر مشاور',
      });
    } else {
      $('#chart-performance').replaceChildren();
    }
    if (!report.agents.length) return container.append(empty('مشاوری ثبت نشده است.'));
    for (const row of report.agents) {
      const line = element('div', 'lead-row');
      line.append(element('strong', '', row.agent.name));
      line.append(element('span', 'tag', row.agent.role === 'manager' ? 'مدیر' : 'مشاور'));
      line.append(element('span', 'tag', row.response_hours === null ? 'بدون پاسخ در بازه' : `میانگین پاسخ ${number(row.response_hours, ' ساعت')}`));
      line.append(element('span', 'tag', `${number(row.replies)} پاسخ`));
      line.append(element('span', 'tag', `${number(row.lead_count)} مشتری`));
      line.append(element('span', 'tag', `${number(row.unanswered_count)} بی‌پاسخ`));
      line.append(element('span', 'tag', `تبدیل ${percent(row.conversion_rate)}`));
      container.append(line);
    }
  } catch (error) {
    container.replaceChildren(empty(`گزارش خوانده نشد: ${error.message}`));
  }
}

function renderAgents() {
  const container = $('#agent-list');
  container.replaceChildren();
  const agents = state.data.agents;
  if (!agents.length) return container.append(empty('مشاوری ثبت نشده است.'));
  for (const agent of agents) {
    const row = element('p', 'agent-row');
    row.append(document.createTextNode(agent.name));
    row.append(element('span', 'tag', agent.role === 'manager' ? 'مدیر' : 'مشاور'));
    container.append(row);
  }
}

function renderReport() {
  const container = $('#report');
  container.replaceChildren();
  const { baseline, current, change } = state.data.measurement;
  container.append(element('p', '', `میانگین زمان پاسخ کنونی: ${current.response_hours === null ? 'داده‌ای نیست' : number(current.response_hours, ' ساعت')}`));
  container.append(element('p', '', `خط پایه: ${baseline ? `${number(baseline.response_hours, ' ساعت')} · نرخ تبدیل ${percent(baseline.conversion_rate)}` : 'ثبت نشده'}`));
  container.append(element('p', '', change ? `تغییر زمان پاسخ: ${number(change.response_hours, ' ساعت')} · تغییر نرخ تبدیل: ${percent(change.conversion_rate)}` : 'برای مقایسه، خط پایه لازم است.'));
}

function showView(name) {
  if (!views[name]) return;
  document.querySelectorAll('.nav-item[data-view]').forEach((item) => item.classList.toggle('active', item.dataset.view === name));
  document.querySelectorAll('.workspace-view').forEach((view) => { view.hidden = view.id !== `${name}-view`; });
  $('#page-title').textContent = views[name];
}

document.querySelectorAll('.nav-item[data-view]').forEach((item) => item.addEventListener('click', () => showView(item.dataset.view)));

const fields = (form) => Object.fromEntries(new FormData(form));

function fillOfficeId(tenant) {
  for (const form of document.querySelectorAll('#connection-form, #manager-form')) form.elements.tenant.value = tenant;
}

$('#connection-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  const tenant = String(data.tenant).trim();
  setStatus('در حال ورود…');
  try {
    const password = String(data.password || '');
    const session = await api('POST', '/v1/sessions', { tenant, name: String(data.name).trim(), ...(password ? { password } : {}) });
    state.tenant = tenant;
    state.token = session.token;
    fillOfficeId(tenant);
    form.elements.name.value = '';
    form.elements.password.value = '';
    await loadWorkspace();
  } catch (error) {
    setStatus(`ورود انجام نشد: ${error.message}`, true);
  }
});

$('#manager-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  state.tenant = String(data.tenant).trim();
  state.token = '';
  state.key = String(data.key).trim();
  fillOfficeId(state.tenant);
  setStatus('در حال اتصال…');
  try {
    await loadWorkspace();
  } catch (error) {
    state.key = '';
    setStatus(`اتصال برقرار نشد: ${error.message}`, true);
  }
});

$('#lead-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  try {
    const payload = {
      name: String(data.get('name')).trim() || null,
      contact: String(data.get('contact')).trim(),
      channel: data.get('channel'),
      body: String(data.get('body')).trim(),
    };
    await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/messages`, payload);
    await loadWorkspace();
    form.reset();
    setStatus('پیام در دفتر ثبت شد.');
  } catch (error) {
    setStatus(`ثبت نشد: ${error.message}`, true);
  }
});

$('#agent-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  const name = String(data.name).trim();
  const role = data.role;
  const password = String(data.password || '');
  try {
    await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/agents`, { name, role, ...(password ? { password } : {}) });
    await loadWorkspace();
    form.reset();
    setStatus(role === 'manager' ? 'مدیر افزوده شد.' : 'مشاور افزوده شد.');
  } catch (error) {
    setStatus(`مشاور افزوده نشد: ${error.message}`, true);
  }
});

$('#listing-form').elements.deal_type.addEventListener('change', (event) => showDealFields(event.currentTarget.value));

$('#listing-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const dealType = data.get('deal_type');
  const submit = form.querySelector('button[type=submit]');
  let payload;
  try {
    payload = {
      title: String(data.get('title')).trim(),
      neighborhood: String(data.get('neighborhood')).trim(),
      bedrooms: Number(data.get('bedrooms')),
      deal_type: dealType,
      price: dealType === 'sale' ? parseAmount(String(data.get('price') || '')) : null,
      deposit: dealType === 'rent' ? parseAmount(String(data.get('deposit') || '')) : null,
      rent: dealType === 'rent' ? parseAmount(String(data.get('rent') || '')) : null,
      area: data.get('area') ? Number(String(data.get('area')).replace(/[^\d.]/g, '')) : null,
    };
    if (!form.dataset.editing) payload.market_status = data.get('pre_market') ? 'pre_market' : 'active';
    if (dealType === 'sale' && !payload.price) throw new Error('برای فایل فروش، قیمت کل لازم است');
    if (dealType === 'rent' && !payload.deposit && !payload.rent) throw new Error('رهن یا اجارهٔ ماهانه را وارد کنید');
  } catch (error) {
    return setStatus(`فایل ثبت نشد: ${error.message}`, true);
  }
  submit.disabled = true;
  const editing = form.dataset.editing;
  try {
    if (editing) {
      await api('PATCH', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings/${encodeURIComponent(editing)}`, payload);
    } else {
      const { alerts } = await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings`, payload);
      if (alerts && alerts.length) {
        setStatus(`فایل ثبت شد و با ${number(alerts.length)} جست‌وجوی ذخیره‌شده جور است: ${alerts.map((alert) => alert.lead_name || alert.lead_contact || alert.search.name).join('، ')}`);
        await loadWorkspace();
        resetListingForm(form);
        return;
      }
    }
    await loadWorkspace();
    resetListingForm(form);
    setStatus(editing ? 'تغییرات فایل ذخیره شد.' : 'فایل در دفتر ثبت شد.');
  } catch (error) {
    setStatus(`فایل ثبت نشد: ${error.message}`, true);
  } finally {
    submit.disabled = false;
  }
});

$('#channel-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const channel = new FormData(form).get('channel');
  const result = $('#channel-result');
  result.replaceChildren();
  try {
    const response = await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/channels/${encodeURIComponent(channel)}`);
    const url = `${location.origin}/v1/channels/${encodeURIComponent(state.tenant)}/${encodeURIComponent(channel)}`;
    result.append(element('p', '', `آدرس webhook: ${url}`));
    result.append(element('p', '', `سرصفحهٔ X-Channel-Secret: ${response.secret}`));
    result.append(element('p', 'empty', 'این کلید فقط همین یک بار نمایش داده می‌شود؛ آن را در تنظیمات کانال ذخیره کنید.'));
    setStatus('کلید کانال ساخته شد.');
  } catch (error) {
    setStatus(`کلید کانال ساخته نشد: ${error.message}`, true);
  }
});

$('#performance-form').addEventListener('submit', (event) => {
  event.preventDefault();
  renderPerformance();
});

$('#range-select').addEventListener('change', async (event) => {
  state.days = Number(event.currentTarget.value) || 30;
  try {
    state.analytics = await api('GET', `${officePath()}/analytics?days=${state.days}`);
    renderStats();
    renderCharts();
    renderBadges();
    setStatus(`نمودارها برای ${number(state.days)} روز گذشته به‌روز شد.`);
  } catch (error) {
    setStatus(`بازهٔ گزارش خوانده نشد: ${error.message}`, true);
  }
});

$('#refresh').addEventListener('click', async () => {
  try {
    await loadWorkspace();
  } catch (error) {
    setStatus(`تازه‌سازی ناموفق: ${error.message}`, true);
  }
});

$('#disconnect').addEventListener('click', async () => {
  const tenant = state.tenant;
  if (state.token) {
    try {
      await api('DELETE', '/v1/sessions');
    } catch {
      // The local session is dropped either way; a stale token expires with the next request.
    }
  }
  state.tenant = '';
  state.key = '';
  state.token = '';
  state.data = null;
  state.analytics = null;
  state.demo = false;
  $('#demo-enter').hidden = !state.demoAvailable;
  fillOfficeId(tenant);
  $('#workspace').hidden = true;
  $('#lead-detail').hidden = true;
  $('#viewer-badge').textContent = '';
  $('#agent-form-wrap').hidden = false;
  $('#channel-panel').hidden = false;
  $('#channel-result').replaceChildren();
  $('#cold-list').replaceChildren();
  $('#performance-report').replaceChildren();
  resetListingForm($('#listing-form'));
  document.querySelectorAll('.nav-item[data-view="team"]').forEach((item) => { item.hidden = false; });
  $('#connection-panel').hidden = false;
  $('#refresh').disabled = true;
  $('#disconnect').hidden = true;
  $('#range-control').hidden = true;
  $('#office-meta').textContent = '';
  $('#office-name').textContent = 'دفتر متصل نشده';
  setStatus('اتصال قطع شد.');
});

function toggleFieldGroup(formSelector, attribute, value) {
  document.querySelectorAll(`${formSelector} [${attribute}]`).forEach((label) => {
    label.hidden = label.getAttribute(attribute) !== value;
  });
}

for (const selector of ['#budget-form', '#commission-form', '#search-form']) {
  const attribute = selector === '#budget-form' ? 'data-budget' : selector === '#commission-form' ? 'data-commission' : 'data-search';
  $(selector).elements.deal_type.addEventListener('change', (event) => toggleFieldGroup(selector, attribute, event.currentTarget.value));
}

$('#budget-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  const result = $('#budget-result');
  try {
    const payload = {
      deal_type: data.deal_type,
      savings: parseAmount(String(data.savings || '')) || 0,
      monthly_income: parseAmount(String(data.monthly_income || '')),
    };
    if (data.deal_type === 'sale') payload.max_price = parseAmount(String(data.max_price || ''));
    else {
      payload.max_deposit = parseAmount(String(data.max_deposit || ''));
      payload.max_rent = parseAmount(String(data.max_rent || ''));
    }
    const answer = await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/budget`, payload);
    result.replaceChildren();
    if (answer.deal_type === 'sale') {
      result.append(element('p', '', `سقف بودجه: ${amount(answer.budget)} · آوردهٔ نقدی: ${amount(answer.savings)}`));
      result.append(element('p', '', answer.financed
        ? `بخش تأمین‌مالی‌شده: ${amount(answer.financed)} · قسط ماهانه با سود ${number(answer.annual_profit_rate * 100)}٪: ${amount(answer.monthly_payment)}`
        : 'با پول نقد فعلی، فایل بدون وام در دسترس است.'));
      if (answer.monthly_payment_share_of_income !== null) {
        result.append(element('p', '', `سهم قسط از درآمد ماهانه: ${percent(answer.monthly_payment_share_of_income)}`));
      }
    } else {
      result.append(element('p', '', `سقف رهن: ${amount(answer.max_deposit)} · سقف اجاره: ${amount(answer.max_rent)} · معادل رهنی: ${amount(answer.rahn_equivalent)}`));
      if (answer.deposit_gap) {
        result.append(element('p', '', `برای پرداخت رهن کامل ${amount(answer.deposit_gap)} کم دارید؛ با پول نقد فعلی، اجارهٔ حدود ${amount(answer.rent_with_savings)} در دسترس است.`));
      }
    }
    setStatus('محاسبه انجام شد.');
  } catch (error) {
    result.replaceChildren(empty(`محاسبه انجام نشد: ${error.message}`));
  }
});

$('#commission-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  const result = $('#commission-result');
  try {
    const payload = { deal_type: data.deal_type };
    if (data.deal_type === 'sale') payload.price = parseAmount(String(data.price || ''));
    else payload.rent = parseAmount(String(data.rent || ''));
    const answer = await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/commission`, payload);
    result.replaceChildren(element('p', '', `کمیسیون کل: ${amount(answer.total)} · سهم هر طرف: ${amount(answer.per_side)}`));
  } catch (error) {
    result.replaceChildren(empty(`محاسبه انجام نشد: ${error.message}`));
  }
});

$('#convert-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  const result = $('#convert-result');
  try {
    const answer = await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/convert-rahn`, {
      deposit: parseAmount(String(data.deposit)) || 0,
      rent: parseAmount(String(data.rent)) || 0,
    });
    result.replaceChildren(
      element('p', '', `معادل کل: ${amount(answer.rahn_equivalent)}`),
      element('p', '', `اگر همهٔ پول رهن شود: اجارهٔ صفر · اگر رهن صفر شود: اجارهٔ ${amount(answer.rent_if_deposit_is_zero)}`),
    );
  } catch (error) {
    result.replaceChildren(empty(`تبدیل انجام نشد: ${error.message}`));
  }
});

$('#compare-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const selected = new FormData(event.currentTarget).getAll('ids');
  const result = $('#compare-result');
  try {
    const { listings } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/compare?ids=${encodeURIComponent(selected.join(','))}`);
    result.replaceChildren();
    for (const listing of listings) {
      const row = element('div', 'lead-row');
      row.append(element('strong', '', listing.title));
      row.append(element('span', 'tag', listing.neighborhood));
      row.append(element('span', 'tag', listingLabel(listing)));
      row.append(element('span', 'tag', `${number(listing.bedrooms)} خواب`));
      if (listing.area) row.append(element('span', 'tag', `${number(listing.area)} متر`));
      if (listing.price_per_meter) row.append(element('span', 'tag', `متری ${amount(listing.price_per_meter)}`));
      if (listing.rent_per_meter) row.append(element('span', 'tag', `اجاره‌متری ${amount(listing.rent_per_meter)}`));
      row.append(element('span', 'tag', `${number(listing.freshness)} روز از آخرین به‌روزرسانی`));
      row.append(element('span', 'tag', listing.verified ? 'تأیید حضوری' : 'تأییدنشده'));
      result.append(row);
    }
  } catch (error) {
    result.replaceChildren(empty(`مقایسه انجام نشد: ${error.message}`));
  }
});

$('#trend-form').addEventListener('submit', (event) => {
  event.preventDefault();
  loadTrend(String(new FormData(event.currentTarget).get('neighborhood') || '').trim());
});

$('#search-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  try {
    const payload = { name: String(data.name).trim(), deal_type: data.deal_type };
    const neighborhood = String(data.neighborhood || '').trim();
    if (neighborhood) payload.neighborhood = neighborhood;
    if (data.lead_id) payload.lead_id = data.lead_id;
    if (data.deal_type === 'sale') payload.max_price = parseAmount(String(data.max_price || ''));
    else {
      payload.max_deposit = parseAmount(String(data.max_deposit || ''));
      payload.max_rent = parseAmount(String(data.max_rent || ''));
    }
    await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/saved-searches`, payload);
    await loadWorkspace();
    form.reset();
    toggleFieldGroup('#search-form', 'data-search', 'sale');
    setStatus('جست‌وجوی ذخیره‌شده ساخته شد؛ از این به بعد فایل‌های جور هشدار می‌دهند.');
  } catch (error) {
    setStatus(`جست‌وجو ذخیره نشد: ${error.message}`, true);
  }
});

$('#today').textContent = new Intl.DateTimeFormat('fa-IR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());

const OFFER_STATUSES = {
  open: 'زنده', countered: 'پاسخ متقابل', accepted: 'قبول‌شده', rejected: 'ردشده', withdrawn: 'پس‌گرفته',
};

const ASSIGN_REASONS = {
  'no open leads right now': 'بار کاری خالی',
  'strong conversion rate': 'نرخ تبدیل بالا',
  'replies within hours': 'پاسخ سریع',
  'has worked this neighbourhood': 'سابقهٔ همین محله',
};

function offerAmount(offer, listing) {
  return listing && listing.deal_type === 'rent' ? offer.rent : offer.price;
}

function renderOffers() {
  renderOfferOptions();
  const container = $('#offer-list');
  container.replaceChildren();
  const offers = state.data.offers || [];
  if (!offers.length) return container.append(empty('پیشنهادی ثبت نشده است.'));
  for (const offer of offers) {
    const listing = state.data.listings.find((item) => item.id === offer.listing_id);
    const lead = state.data.leads.find((item) => item.id === offer.lead_id);
    const row = element('div', 'lead-row');
    row.append(element('strong', '', listing ? listing.title : 'فایل'));
    row.append(element('span', 'tag', lead ? (lead.name || lead.contact) : 'خریدار'));
    row.append(element('span', 'tag', offerAmount(offer, listing) ? amount(offerAmount(offer, listing)) : 'بدون مبلغ'));
    if (offer.deposit) row.append(element('span', 'tag', `رهن ${amount(offer.deposit)}`));
    const asking = listing && (listing.deal_type === 'rent' ? listing.rent : listing.price);
    const offered = offerAmount(offer, listing);
    if (asking && offered) {
      const pct = (offered - asking) / asking * 100;
      row.append(element('span', `tag ${pct < -10 ? 'overdue' : ''}`.trim(), `${number(pct)}٪ نسبت به قیمت`));
    }
    row.append(element('span', 'tag', OFFER_STATUSES[offer.status] || offer.status));
    if (offer.status === 'open' || offer.status === 'countered') {
      for (const [status, label] of [['countered', 'پاسخ متقابل'], ['accepted', 'قبول'], ['rejected', 'رد']]) {
        const button = element('button', 'outline-button', label);
        button.type = 'button';
        button.addEventListener('click', async () => {
          button.disabled = true;
          try {
            await api('PATCH', `/v1/tenants/${encodeURIComponent(state.tenant)}/offers/${encodeURIComponent(offer.id)}`, { status });
            await loadWorkspace();
            setStatus(status === 'accepted' ? 'پیشنهاد قبول شد و بقیهٔ پیشنهادهای زنده رد شدند.' : 'وضعیت پیشنهاد به‌روز شد.');
          } catch (error) {
            setStatus(`وضعیت ذخیره نشد: ${error.message}`, true);
            button.disabled = false;
          }
        });
        row.append(button);
      }
    }
    container.append(row);
  }
}

async function renderPreMarket() {
  const container = $('#pre-market-list');
  container.replaceChildren();
  const files = state.data.listings.filter((listing) => listing.market_status === 'pre_market');
  if (!files.length) return container.append(empty('فایل زیرمینی‌ای نیست.'));
  for (const listing of files) {
    const card = element('div', 'pre-market-card');
    const head = element('div', 'lead-row');
    head.append(element('strong', '', listing.title));
    head.append(element('span', 'tag', listing.neighborhood));
    head.append(element('span', 'tag', listingLabel(listing)));
    const release = element('button', 'outline-button', 'انتشار در دفتر');
    release.type = 'button';
    release.addEventListener('click', async () => {
      release.disabled = true;
      try {
        await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings/${encodeURIComponent(listing.id)}/market-status`, { status: 'active' });
        await loadWorkspace();
        setStatus('فایل منتشر شد؛ از این پس در تطبیق و جست‌وجوی ذخیره‌شده دیده می‌شود.');
      } catch (error) {
        setStatus(`انتشار انجام نشد: ${error.message}`, true);
        release.disabled = false;
      }
    });
    head.append(release);
    card.append(head);
    const body = element('div', '', '');
    card.append(body);
    container.append(card);
    loadPreMarketCandidates(listing, body);
  }
}

async function loadPreMarketCandidates(listing, container) {
  container.replaceChildren(empty('در حال خواندن خریداران مناسب…'));
  try {
    const shared = (state.data.pre_market_shares || []).filter((share) => share.listing_id === listing.id);
    const { candidates } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings/${encodeURIComponent(listing.id)}/pre-market-candidates`);
    container.replaceChildren();
    if (shared.length) {
      const names = shared.map((share) => {
        const lead = state.data.leads.find((item) => item.id === share.lead_id);
        return lead ? (lead.name || lead.contact) : 'خریدار';
      });
      container.append(element('p', 'empty', `قبلاً خصوصی دیده‌اند: ${names.join('، ')}`));
    }
    if (!candidates.length) return container.append(empty('خریدار دیگری با این فایل جور نیست.'));
    const form = element('form', 'workspace-form');
    for (const item of candidates) {
      const label = element('label', 'check-label');
      const box = element('input');
      box.type = 'checkbox';
      box.name = 'lead_ids';
      box.value = item.lead.id;
      box.checked = true;
      label.append(box, document.createTextNode(` ${item.lead.name || item.lead.contact} — ${item.reasons.join('، ')}`));
      form.append(label);
    }
    const submit = element('button', 'primary-button', 'اشتراک خصوصی با انتخاب‌شده‌ها');
    submit.type = 'submit';
    form.append(submit);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const leadIds = new FormData(form).getAll('lead_ids');
      if (!leadIds.length) return setStatus('دست‌کم یک خریدار را انتخاب کنید.', true);
      submit.disabled = true;
      try {
        await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings/${encodeURIComponent(listing.id)}/pre-market-share`, { lead_ids: leadIds });
        await loadWorkspace();
        setStatus('فایل خصوصی برای خریداران انتخاب‌شده فرستاده شد.');
      } catch (error) {
        setStatus(`اشتراک انجام نشد: ${error.message}`, true);
        submit.disabled = false;
      }
    });
    container.append(form);
  } catch (error) {
    container.replaceChildren(empty(`خریداران مناسب خوانده نشد: ${error.message}`));
  }
}

async function renderNeighborhoodInsights() {
  const container = $('#neighborhood-insights');
  container.replaceChildren();
  try {
    const { neighborhoods } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/neighborhood-insights`);
    if (!neighborhoods.length) return container.append(empty('برای مقایسه، دست‌کم یک فایل لازم است.'));
    const priced = neighborhoods.filter((row) => row.average_price_per_meter);
    if (priced.length) {
      Charts.barChart(container, {
        items: priced.map((row) => ({ label: row.neighborhood, value: row.average_price_per_meter })),
        format: (value) => `${number(Math.round(value / 1_000_000))} م/متر`,
        summary: 'میانگین قیمت هر متر مربع در محله‌ها',
      });
    }
    for (const row of neighborhoods) {
      const line = element('div', 'lead-row');
      line.append(element('strong', '', row.neighborhood));
      line.append(element('span', 'tag', `${number(row.listing_count)} فایل`));
      line.append(element('span', 'tag', `${number(row.sale_count)} فروش · ${number(row.rent_count)} رهن`));
      line.append(element('span', 'tag', row.average_price_per_meter ? `متری ${amount(row.average_price_per_meter)}` : 'متراژ ثبت نشده'));
      line.append(element('span', 'tag', row.average_rent ? `اجارهٔ میانگین ${amount(row.average_rent)}` : 'بدون فایل اجاره'));
      line.append(element('span', 'tag', row.average_days_on_market === null ? '—' : `${number(row.average_days_on_market)} روز بازار`));
      line.append(element('span', 'tag', `تأیید حضوری ${percent(row.verified_share)}`));
      container.append(line);
    }
  } catch (error) {
    container.append(empty(`مقایسهٔ محله‌ها خوانده نشد: ${error.message}`));
  }
}

$('#search-listings-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  const container = $('#search-results');
  container.replaceChildren(empty('در حال جست‌وجو…'));
  try {
    const query = new URLSearchParams({ q: String(data.q).trim() });
    if (data.include_pre_market) query.set('include_pre_market', 'true');
    const { filters, results } = await api('GET', `/v1/tenants/${encodeURIComponent(state.tenant)}/listings/search?${query}`);
    container.replaceChildren();
    const understood = [];
    if (filters.deal_type) understood.push(filters.deal_type === 'rent' ? 'رهن و اجاره' : 'فروش');
    if (filters.neighborhood) understood.push(filters.neighborhood);
    if (filters.bedrooms !== null && filters.bedrooms !== undefined) understood.push(`${number(filters.bedrooms)} خواب`);
    if (filters.max_price) understood.push(`تا ${amount(filters.max_price)}`);
    if (filters.max_rent) understood.push(`اجاره تا ${amount(filters.max_rent)}`);
    if (filters.max_deposit) understood.push(`رهن تا ${amount(filters.max_deposit)}`);
    container.append(element('p', 'empty', understood.length ? `فهمیدم: ${understood.join(' · ')}` : 'فیلتر مشخصی از جمله برداشت نشد.'));
    if (!results.length) return container.append(empty('فایلی با این شرایط پیدا نشد.'));
    for (const result of results) {
      const row = listingRow(result.listing);
      for (const reason of result.reasons) row.append(element('span', 'tag', SEARCH_REASONS[reason] || reason));
      container.append(row);
    }
  } catch (error) {
    container.replaceChildren(empty(`جست‌وجو انجام نشد: ${error.message}`));
  }
});

const SEARCH_REASONS = {
  'same neighborhood as the request': 'همان محله',
  'within the stated budget': 'در بودجه',
  'within the stated rental budget': 'در بودجهٔ رهن و اجاره',
  'area close to the request': 'متراژ نزدیک',
};

$('#offer-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = fields(form);
  const listing = state.data.listings.find((item) => item.id === data.listing_id);
  if (!listing) return setStatus('ابتدا فایل را انتخاب کنید.', true);
  let amountValue;
  try {
    amountValue = parseAmount(String(data.amount));
  } catch (error) {
    return setStatus(`پیشنهاد ثبت نشد: ${error.message}`, true);
  }
  const payload = { listing_id: data.listing_id, lead_id: data.lead_id };
  if (listing.deal_type === 'rent') payload.rent = amountValue;
  else payload.price = amountValue;
  if (data.note) payload.note = String(data.note).trim();
  const submit = form.querySelector('button[type=submit]');
  submit.disabled = true;
  try {
    const result = await api('POST', `/v1/tenants/${encodeURIComponent(state.tenant)}/offers`, payload);
    await loadWorkspace();
    form.elements.amount.value = '';
    form.elements.note.value = '';
    const gap = result.gap;
    setStatus(gap.gap === null ? 'پیشنهاد ثبت شد.'
      : `پیشنهاد ثبت شد؛ ${number(gap.gap_percent)}٪ نسبت به قیمت درخواستی.`);
  } catch (error) {
    setStatus(`پیشنهاد ثبت نشد: ${error.message}`, true);
  } finally {
    submit.disabled = false;
  }
});


function officePath() {
  return `/v1/tenants/${encodeURIComponent(state.tenant)}`;
}

function workflowButton(label, action) {
  const button = element('button', 'outline-button', label);
  button.type = 'button';
  button.addEventListener('click', async () => {
    button.disabled = true;
    try { await action(); }
    catch (error) { setStatus(error.message, true); }
    finally { button.disabled = false; }
  });
  return button;
}

function workflowDate(value) {
  return new Date(value).toLocaleString('fa-IR', { timeZone: 'Asia/Tehran', dateStyle: 'medium', timeStyle: 'short' });
}

function renderPlaybook() {
  const container = $('#playbook-list');
  container.replaceChildren();
  const rows = state.data.workflows.playbook;
  const signals = new Map();
  for (const shortlist of state.data.workflows.shortlists) {
    if (!shortlist.revoked && Date.parse(shortlist.expires_at) > Date.now()
        && Object.values(shortlist.feedback).includes('viewing_requested')) signals.set(shortlist.lead_id, 'درخواست بازدید از فهرست');
  }
  for (const viewing of state.data.workflows.viewings) {
    if (viewing.requested_at && Date.parse(viewing.starts_at) > Date.now()) signals.set(viewing.lead_id, 'درخواست تغییر زمان بازدید');
  }
  if (!rows.length && !signals.size) container.append(empty('اقدام فعالی برای پیگیری نیست.'));
  for (const [leadId, signal] of signals) {
    const lead = state.data.leads.find((entry) => entry.id === leadId);
    if (!lead) continue;
    const row = element('div', 'lead-row');
    row.append(element('strong', '', lead.name || lead.contact), element('span', 'tag', signal),
      workflowButton('باز کردن مکالمه', () => { showView('inbox'); renderDetail(lead); }));
    container.append(row);
  }
  for (const row of rows) {
    const item = element('div', 'lead-row');
    const lead = state.data.leads.find((entry) => entry.id === row.lead_id);
    item.append(element('strong', '', row.lead_name),
      element('span', 'tag', row.action === 'respond' ? 'پاسخ به مشتری' : 'پیگیری پس از پاسخ'),
      element('span', 'tag', `${row.owner_name || 'صف مدیر'} · ${workflowDate(row.due_at)}`));
    if (row.escalated) item.append(element('span', 'tag', row.overdue ? 'مهلت گذشته' : 'در صف مدیر'));
    if (lead) item.append(workflowButton('باز کردن مکالمه', () => {
      showView('inbox');
      renderDetail(lead);
    }));
    if (row.action === 'check_in') item.append(workflowButton('پیگیری انجام شد', async () => {
      await api('POST', `${officePath()}/leads/${row.lead_id}/check-in`, { message_id: row.message_id });
      await loadWorkspace();
    }));
    container.append(item);
  }
}

function renderLeadWorkflows(lead, detail) {
  const data = state.data.workflows;
  const leadPath = `${officePath()}/leads/${encodeURIComponent(lead.id)}`;
  const reload = async () => {
    await loadWorkspace();
    const current = state.data.leads.find((entry) => entry.id === lead.id);
    if (current) renderDetail(current);
  };
  if (lead.messages.some((message) => message.direction === 'inbound')) {
    const intake = element('section', 'draft-box');
    const result = element('div');
    intake.append(element('h3', '', 'بازبینی نیاز مشتری'), workflowButton('خواندن برداشت هوشیار', async () => {
      const preview = await api('GET', `${leadPath}/intake`);
      result.replaceChildren();
      if (preview.question) result.append(element('p', 'intent', preview.question));
      if (preview.reviewed) result.append(element('p', '', 'این پیام قبلاً بازبینی شده است.'));
      const form = element('div', 'workspace-form');
      const purpose = element('select');
      const fields = {};
      for (const [value, label] of [['', 'نوع معامله'], ['rent', 'اجاره'], ['buy', 'خرید'], ['sell', 'فروش']]) {
        purpose.append(new Option(label, value));
      }
      purpose.value = preview.proposed.purpose || '';
      const purposeLabel = element('label', '', 'نوع معامله');
      purposeLabel.append(purpose);
      form.append(purposeLabel);
      for (const [key, label] of [['neighborhood', 'محله'], ['price', 'قیمت (تومان)'], ['deposit', 'ودیعه (تومان)'], ['rent', 'اجاره (تومان)']]) {
        const field = element('input');
        field.value = preview.proposed[key] ?? '';
        if (key !== 'neighborhood') field.inputMode = 'numeric';
        const fieldLabel = element('label', '', label);
        fieldLabel.append(field);
        form.append(fieldLabel);
        fields[key] = field;
      }
      const toggle = () => {
        fields.price.parentElement.hidden = purpose.value === 'rent';
        fields.deposit.parentElement.hidden = fields.rent.parentElement.hidden = purpose.value !== 'rent';
      };
      purpose.addEventListener('change', toggle);
      toggle();
      form.append(workflowButton('تأیید و اعمال در تطبیق', async () => {
        const values = { message_id: preview.message_id, purpose: purpose.value, neighborhood: fields.neighborhood.value };
        for (const key of (purpose.value === 'rent' ? ['deposit', 'rent'] : ['price'])) {
          const raw = fields[key].value.trim();
          const value = /^[0۰٠]+$/.test(raw) ? 0 : raw ? parseAmount(raw) : null;
          if (raw && !Number.isSafeInteger(value)) throw new Error('مبلغ را به تومان و به‌صورت عدد صحیح وارد کنید.');
          values[key] = value;
        }
        await api('PATCH', `${leadPath}/intake`, values);
        await reload();
      }));
      result.append(form);
    }), result);
    detail.append(intake);
  }

  const share = element('section', 'draft-box');
  const picker = element('select');
  picker.multiple = true;
  picker.size = 4;
  for (const listing of state.data.listings.filter((item) => item.market_status === 'active')) {
    picker.append(new Option(`${listing.title} — ${listing.neighborhood}`, listing.id));
  }
  const label = element('label', '', 'فایل‌های فعال برای اشتراک (تا ۱۲ مورد)');
  label.append(picker);
  const output = element('div');
  const history = element('div');
  const feedback = { interested: 'علاقه‌مند', not_interested: 'علاقه ندارد', viewing_requested: 'درخواست بازدید' };
  function showShortlist(row) {
    const item = element('div', 'lead-row');
    item.append(element('strong', '', `فهرست ${number(row.listing_ids.length)} فایل`),
      element('span', 'tag', row.revoked ? 'لغوشده' : `انقضا: ${workflowDate(row.expires_at)}`));
    for (const [id, value] of Object.entries(row.feedback)) {
      const listing = state.data.listings.find((entry) => entry.id === id);
      item.append(element('span', 'tag', `${listing?.title || 'فایل'}: ${feedback[value]}`));
    }
    if (!row.revoked) item.append(workflowButton('لغو دسترسی', async () => {
      await api('DELETE', `${leadPath}/shortlists`, { shortlist_id: row.id });
      await reload();
    }));
    history.append(item);
  }
  share.append(element('h3', '', 'فهرست خصوصی مشتری'), label,
    workflowButton('ساخت پیوند هفت‌روزه', async () => {
      const listing_ids = Array.from(picker.selectedOptions, (option) => option.value);
      if (!listing_ids.length || listing_ids.length > 12) throw new Error('۱ تا ۱۲ فایل انتخاب کنید.');
      const { token, shortlist } = await api('POST', `${leadPath}/shortlists`, { listing_ids });
      const link = element('input');
      link.readOnly = true;
      link.value = new URL(`/shortlist#${token}`, location.origin).href;
      link.setAttribute('aria-label', 'پیوند خصوصی مشتری');
      output.replaceChildren(element('p', '', 'پیوند را فقط با مشتری موردنظر به اشتراک بگذارید؛ هر دارندهٔ پیوند دسترسی دارد.'), link);
      link.select();
      showShortlist(shortlist);
    }), output, history);
  for (const row of data.shortlists.filter((entry) => entry.lead_id === lead.id)) showShortlist(row);
  detail.append(share);

  const viewingLabels = { scheduled: 'برنامه‌ریزی‌شده', proposed: 'پیشنهادی', confirmed: 'تأییدشده',
    rescheduled: 'زمان جدید پیشنهادی', done: 'انجام‌شده', cancelled: 'لغوشده', no_show: 'عدم حضور' };
  const visitList = element('section', 'draft-box');
  visitList.append(element('h3', '', 'وضعیت بازدیدهای مشتری'));
  for (const viewing of data.viewings.filter((entry) => entry.lead_id === lead.id)) {
    const row = element('div', 'lead-row');
    const listing = state.data.listings.find((entry) => entry.id === viewing.listing_id);
    row.append(element('strong', '', listing?.title || 'بازدید'),
      element('span', 'tag', `${workflowDate(viewing.starts_at)} · ${viewingLabels[viewing.status]}`));
    if (viewing.requested_at) row.append(element('span', 'tag', 'مشتری درخواست تغییر زمان داده است'));
    if (['scheduled', 'proposed', 'rescheduled', 'confirmed'].includes(viewing.status)) {
      const visitPath = `${officePath()}/viewings/${viewing.id}`;
      for (const status of ['confirmed', 'done', 'cancelled', 'no_show'].filter((value) => value !== viewing.status)) {
        row.append(workflowButton(viewingLabels[status], async () => {
          await api('PATCH', visitPath, { status });
          await reload();
        }));
      }
      const time = element('input');
      time.type = 'datetime-local';
      time.setAttribute('aria-label', 'زمان جدید بازدید');
      row.append(time, workflowButton('ثبت زمان جدید', async () => {
        if (!time.value) throw new Error('زمان جدید را وارد کنید.');
        await api('PATCH', visitPath, { status: 'rescheduled', starts_at: new Date(time.value).toISOString() });
        await reload();
      }));
    }
    visitList.append(row);
  }
  detail.append(visitList);

  for (const deal of data.deals.filter((entry) => entry.lead_id === lead.id)) {
    const box = element('section', 'draft-box');
    const path = `${officePath()}/offers/${deal.offer_id}/deal`;
    const advance = async (payload) => { await api('PATCH', path, payload); await reload(); };
    const offer = state.data.offers.find((entry) => entry.id === deal.offer_id);
    const listing = state.data.listings.find((entry) => entry.id === offer?.listing_id);
    const label = { open: 'در حال انجام', closed: 'بسته‌شده', fallen_through: 'ناموفق' };
    box.append(element('h3', '', `چک‌لیست معامله${listing ? `: ${listing.title}` : ''} — ${label[deal.status]}`));
    for (const step of deal.steps) {
      const row = element('div', 'lead-row');
      const owner = state.data.agents.find((entry) => entry.id === step.owner_id);
      row.append(element('strong', '', step.label), element('span', 'tag', `${owner?.name || 'صف مدیر'} · ${workflowDate(step.due_at)}`));
      if (step.completed_at) row.append(element('span', 'tag', 'انجام شد'));
      else if (deal.status === 'open') {
        const ownerSelect = element('select');
        ownerSelect.setAttribute('aria-label', 'مسئول اقدام');
        ownerSelect.append(new Option('انتخاب مسئول', ''));
        for (const agent of state.data.agents) ownerSelect.append(new Option(agent.name, agent.id));
        ownerSelect.value = step.owner_id || '';
        const due = element('input');
        due.type = 'datetime-local';
        due.setAttribute('aria-label', 'مهلت جدید');
        row.append(workflowButton('انجام شد', () => advance({ action: 'complete_step', step_id: step.id })),
          ownerSelect, due, workflowButton('ذخیره مسئول و مهلت', () => advance({ action: 'plan_step', step_id: step.id,
            owner_id: ownerSelect.value, due_at: due.value ? new Date(due.value).toISOString() : step.due_at })));
      }
      box.append(row);
    }
    if (deal.status === 'open') {
      if (deal.steps.every((step) => step.completed_at)) box.append(workflowButton('بستن معامله', () => advance({ action: 'closed' })));
      box.append(workflowButton('ثبت معاملهٔ ناموفق', () => {
        if (window.confirm('این معامله ناموفق ثبت شود؟')) return advance({ action: 'fallen_through' });
      }));
    }
    detail.append(box);
  }
}

async function openDemo() {
  try {
    const response = await fetch('/v1/demo-session', { cache: 'no-store' });
    if (!response.ok) return false;
    const demo = await response.json();
    state.tenant = demo.tenant;
    state.token = demo.token;
    state.key = '';
    state.demo = true;
    state.demoAvailable = true;
    fillOfficeId(demo.tenant);
    $('#demo-enter').hidden = true;
    await loadWorkspace();
    return true;
  } catch {
    return false;
  }
}

$('#demo-enter').addEventListener('click', async () => {
  setStatus('در حال باز کردن دفتر نمایشی…');
  if (!(await openDemo())) setStatus('دفتر نمایشی روی این سرور فعال نیست.', true);
});

// The demo office opens on its own; a real office still shows the sign-in panel.
openDemo();
