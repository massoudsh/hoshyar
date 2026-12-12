'use strict';

/* Dependency-free SVG charts. Every function draws into a container element and
   also sets an aria-label summary, so the numbers stay readable without colour. */
const Charts = (() => {
  const NS = 'http://www.w3.org/2000/svg';
  const COLORS = ['#0d7d76', '#c95048', '#d99a2b', '#3f6f9a', '#7a5c9e', '#5d8a66', '#b0603f', '#4c7a8a'];
  const fa = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 1 });
  const fmt = (value) => (value === null || value === undefined ? '—' : fa.format(value));

  function node(tag, attrs = {}, content) {
    const item = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs)) item.setAttribute(key, value);
    if (content !== undefined) item.textContent = content;
    return item;
  }

  function root(container, width, height, label) {
    container.replaceChildren();
    container.classList.add('chart');
    const svg = node('svg', {
      viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': label,
      preserveAspectRatio: 'xMidYMid meet', class: 'chart-svg',
    });
    container.append(svg);
    return svg;
  }

  function emptyState(container, message) {
    container.replaceChildren();
    const note = document.createElement('p');
    note.className = 'empty';
    note.textContent = message;
    container.append(note);
  }

  function niceMax(value) {
    if (!value || value <= 0) return 1;
    const magnitude = 10 ** Math.floor(Math.log10(value));
    const step = magnitude / 2;
    return Math.ceil(value / step) * step;
  }

  function legend(container, items) {
    const row = document.createElement('div');
    row.className = 'chart-legend';
    for (const item of items) {
      const chip = document.createElement('span');
      const dot = document.createElement('i');
      dot.style.background = item.color;
      chip.append(dot, document.createTextNode(item.label));
      row.append(chip);
    }
    container.append(row);
  }

  function lineChart(container, { labels, series, format = fmt, height = 250, width = 680, summary }) {
    const values = series.flatMap((item) => item.values);
    if (!labels.length || !values.some((value) => value > 0)) {
      return emptyState(container, 'برای این بازه داده‌ای ثبت نشده است.');
    }
    const pad = { top: 18, right: 18, bottom: 30, left: 54 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const max = niceMax(Math.max(...values));
    const x = (index) => pad.left + (labels.length === 1 ? plotW / 2 : (index / (labels.length - 1)) * plotW);
    const y = (value) => pad.top + plotH - (value / max) * plotH;

    const svg = root(container, width, height, summary || series.map((item) => item.name).join('، '));
    for (let step = 0; step <= 4; step += 1) {
      const value = (max / 4) * step;
      const lineY = y(value);
      svg.append(node('line', { x1: pad.left, x2: width - pad.right, y1: lineY, y2: lineY, class: 'chart-gridline' }));
      svg.append(node('text', { x: pad.left - 8, y: lineY + 4, class: 'chart-axis', 'text-anchor': 'end' }, format(value)));
    }
    const tickEvery = Math.max(1, Math.ceil(labels.length / 6));
    labels.forEach((label, index) => {
      if (index % tickEvery && index !== labels.length - 1) return;
      svg.append(node('text', { x: x(index), y: height - 8, class: 'chart-axis', 'text-anchor': 'middle' }, label));
    });
    for (const item of series) {
      const points = item.values.map((value, index) => `${x(index)},${y(value)}`).join(' ');
      if (item.area !== false) {
        const area = `${pad.left},${y(0)} ${points} ${x(labels.length - 1)},${y(0)}`;
        svg.append(node('polygon', { points: area, fill: item.color, opacity: 0.08 }));
      }
      svg.append(node('polyline', { points, fill: 'none', stroke: item.color, 'stroke-width': 2.2,
                                    'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
      item.values.forEach((value, index) => {
        const dot = node('circle', { cx: x(index), cy: y(value), r: 2.6, fill: item.color });
        dot.append(node('title', {}, `${labels[index]} — ${format(value)}`));
        svg.append(dot);
      });
    }
    if (series.length > 1) legend(container, series.map((item) => ({ label: item.name, color: item.color })));
  }

  function barChart(container, { items, format = fmt, color = COLORS[0], summary, labelWidth = 118 }) {
    if (!items.length) return emptyState(container, 'داده‌ای برای نمایش نیست.');
    const width = 680;
    const rowHeight = 34;
    const height = items.length * rowHeight + 12;
    const max = Math.max(...items.map((item) => item.value || 0)) || 1;
    const svg = root(container, width, height, summary || 'نمودار میله‌ای');
    items.forEach((item, index) => {
      const top = index * rowHeight + 8;
      const trackW = width - labelWidth - 76;
      const length = Math.max(2, ((item.value || 0) / max) * trackW);
      svg.append(node('text', { x: width - 8, y: top + 16, class: 'chart-label', 'text-anchor': 'end' }, item.label));
      svg.append(node('rect', { x: width - labelWidth - trackW, y: top + 6, width: trackW, height: 14,
                                rx: 7, class: 'chart-track' }));
      svg.append(node('rect', { x: width - labelWidth - length, y: top + 6, width: length, height: 14,
                                rx: 7, fill: item.color || color }));
      svg.append(node('text', { x: width - labelWidth + 8, y: top + 17, class: 'chart-value',
                                'text-anchor': 'start' }, format(item.value)));
    });
  }

  function donutChart(container, { items, centerValue, centerLabel, format = fmt, summary }) {
    const total = items.reduce((sum, item) => sum + (item.value || 0), 0);
    if (!total) return emptyState(container, 'داده‌ای برای نمایش نیست.');
    const width = 320;
    const height = 260;
    const cx = width / 2;
    const cy = height / 2;
    const radius = 92;
    const thickness = 26;
    const svg = root(container, width, height, summary || 'نمودار سهم');
    let angle = -Math.PI / 2;
    items.forEach((item, index) => {
      const share = (item.value || 0) / total;
      const end = angle + share * Math.PI * 2;
      const large = end - angle > Math.PI ? 1 : 0;
      const outer = radius;
      const inner = radius - thickness;
      const arc = [
        `M ${cx + outer * Math.cos(angle)} ${cy + outer * Math.sin(angle)}`,
        `A ${outer} ${outer} 0 ${large} 1 ${cx + outer * Math.cos(end)} ${cy + outer * Math.sin(end)}`,
        `L ${cx + inner * Math.cos(end)} ${cy + inner * Math.sin(end)}`,
        `A ${inner} ${inner} 0 ${large} 0 ${cx + inner * Math.cos(angle)} ${cy + inner * Math.sin(angle)}`,
        'Z',
      ].join(' ');
      const slice = node('path', { d: arc, fill: item.color || COLORS[index % COLORS.length] });
      slice.append(node('title', {}, `${item.label}: ${format(item.value)}`));
      svg.append(slice);
      angle = end;
    });
    if (centerValue !== undefined) {
      svg.append(node('text', { x: cx, y: cy + 2, class: 'chart-center-value', 'text-anchor': 'middle' }, centerValue));
      svg.append(node('text', { x: cx, y: cy + 22, class: 'chart-center-label', 'text-anchor': 'middle' }, centerLabel || ''));
    }
    legend(container, items.map((item, index) => ({ label: `${item.label} · ${format(item.value)}`,
                                                    color: item.color || COLORS[index % COLORS.length] })));
  }

  function funnelChart(container, { stages, summary }) {
    if (!stages.length || !stages[0].value) return emptyState(container, 'داده‌ای برای قیف نیست.');
    const width = 680;
    const rowHeight = 42;
    const height = stages.length * rowHeight + 8;
    const top = stages[0].value;
    const svg = root(container, width, height, summary || 'قیف تبدیل');
    stages.forEach((stage, index) => {
      const share = top ? stage.value / top : 0;
      const barW = Math.max(3, share * (width - 240));
      const y = index * rowHeight + 10;
      svg.append(node('text', { x: width - 8, y: y + 20, class: 'chart-label', 'text-anchor': 'end' }, stage.label));
      svg.append(node('rect', { x: width - 128 - barW, y, width: barW, height: 28, rx: 6,
                                fill: COLORS[index % COLORS.length], opacity: 0.9 }));
      svg.append(node('text', { x: width - 120, y: y + 19, class: 'chart-value', 'text-anchor': 'start' },
        `${fmt(stage.value)} · ${fmt(Math.round(share * 100))}٪`));
    });
  }

  function sparkline(container, values, color = COLORS[0]) {
    if (!values.length || !values.some((value) => value > 0)) return;
    const width = 120;
    const height = 34;
    const max = Math.max(...values) || 1;
    const step = values.length === 1 ? 0 : width / (values.length - 1);
    const points = values.map((value, index) => `${index * step},${height - (value / max) * (height - 4) - 2}`).join(' ');
    const svg = node('svg', { viewBox: `0 0 ${width} ${height}`, class: 'sparkline', 'aria-hidden': 'true' });
    svg.append(node('polyline', { points, fill: 'none', stroke: color, 'stroke-width': 2,
                                  'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
    container.append(svg);
  }

  return { lineChart, barChart, donutChart, funnelChart, sparkline, colors: COLORS, format: fmt };
})();
