// entry.js — сторінка одного допису бортжурналу (оформлена як стаття в блозі).
// Дані: GET /garage/entries/{id}; голосування: POST /cars/{car}/entries/{entry}/vote

let entry = null;
const ENTRY_ID = new URLSearchParams(location.search).get('id');
const HUES = [215, 355, 160, 265, 195, 25];

function brandHue(str) {
    let h = 0;
    for (const ch of String(str)) h = (h * 31 + ch.charCodeAt(0)) % 997;
    return HUES[h % HUES.length];
}
function safeImg(url) { return typeof url === 'string' && /^(https?:\/\/|data:image\/)/i.test(url); }
function fullDate(ts) {
    const d = new Date(ts);
    return d.toLocaleDateString('uk-UA', { day: 'numeric', month: 'long', year: 'numeric' });
}

document.addEventListener('DOMContentLoaded', () => {
    if (!ENTRY_ID || !/^\d+$/.test(ENTRY_ID)) { showError('Допис не знайдено'); return; }
    loadEntry();
    document.addEventListener('autospilnota:auth', loadEntry);      // після входу змінюється «мій» голос
    document.getElementById('post').addEventListener('click', (e) => {
        const vb = e.target.closest('.vote-btn');
        if (vb) return onVote(vb);
        if (e.target.closest('#shareBtn')) return share();
        if (e.target.closest('[data-action="retry"]')) loadEntry();
    });
});

function showError(msg, retry) {
    document.getElementById('post').innerHTML = `<div class="post-error">${escapeHtml(msg)}${retry
        ? '<div style="margin-top:12px;"><button class="btn-red" data-action="retry"><i class="ti ti-refresh"></i> Спробувати ще</button></div>' : ''}</div>`;
}

async function loadEntry() {
    try {
        entry = await api('GET', `/garage/entries/${ENTRY_ID}`);
    } catch (e) {
        if (e.status === 404) showError('Допис не знайдено або він приватний');
        else if (!entry) showError(e.message || 'Не вдалося завантажити', true);
        return;
    }
    render();
}

function paragraphs(text) {
    const parts = String(text || '').split(/\n{2,}/).map(s => s.trim()).filter(Boolean);
    return parts.map(p => `<p>${escapeHtml(p).replace(/\n/g, '<br>')}</p>`).join('');
}

function votePill() {
    const info = ENTRY_TYPES[getEntryType(entry)];
    const mine = entry.my_vote || 0;
    return voteButtonsHtml({
        score: entry.score || 0, up: mine > 0, down: mine < 0,
        attrs: `data-car-id="${entry.car_id}" data-entry-id="${entry.id}"`,
        upLabel: info.upLabel, cls: 'vote-pill-v',
    });
}

function render() {
    const e = entry;
    const type = getEntryType(e), info = ENTRY_TYPES[type];
    const carName = `${e.car_make} ${e.car_model}`;
    document.title = `${e.title} — АвтоСпільнота`;
    const back = document.getElementById('backLink');
    back.href = `car.html?id=${e.car_id}`;
    back.innerHTML = `<i class="ti ti-arrow-left"></i> ${escapeHtml(carName)}`;

    const cover = safeImg(e.cover)
        ? `<figure class="post-cover"><img src="${escapeHtml(e.cover)}" alt="" onerror="this.closest('figure').remove()"></figure>`
        : `<figure class="post-cover"><div class="post-cover-ph" style="background:linear-gradient(135deg,hsl(${brandHue(carName)},55%,38%),hsl(${(brandHue(carName) + 40) % 360},60%,26%));"><i class="ti ${info.icon}"></i></div></figure>`;

    document.getElementById('post').innerHTML = `
        ${cover}
        <div class="post-body">
            <div class="post-kicker">
                <span class="type-badge type-${type}"><i class="ti ${info.icon}"></i> ${info.label}</span>
                <span>${fullDate(e.timestamp)}</span>
                ${e.cost !== null && e.cost !== undefined ? `<span class="post-money"><i class="ti ti-cash"></i> ${formatMoney(e.cost, e.currency)}${e.mileage !== null && e.mileage !== undefined ? ' · ' + e.mileage.toLocaleString('uk-UA') + ' км' : ''}</span>` : ''}
            </div>
            <h1 class="post-title">${escapeHtml(e.title)}</h1>
            <div class="post-byline">
                <span class="post-avatar">${escapeHtml(getInitials(e.owner))}</span>
                <a class="post-author" href="profile.html?user=${encodeURIComponent(e.owner)}">${escapeHtml(e.owner)}</a>
                <span>·</span>
                <a class="post-carlink" href="car.html?id=${e.car_id}"><i class="ti ti-car"></i> ${escapeHtml(carName)}${e.car_year ? ', ' + e.car_year : ''}${e.engine_code ? ' · ' + escapeHtml(e.engine_code) : ''}</a>
            </div>
            <div class="post-text">${paragraphs(e.text) || '<p style="color:var(--text-hint);">Автор не додав опису.</p>'}</div>
            ${(e.tags || []).length ? `<div class="post-tags">${e.tags.map(t => `<span class="tag">${escapeHtml(t)}</span>`).join('')}</div>` : ''}
        </div>
        <div class="post-actions">
            ${votePill()}
            ${bmBtn('entry', e.id)}
            <span class="spacer"></span>
            ${reportBtn('entry', e.id, e.owner)}
            <button type="button" class="post-share" id="shareBtn"><i class="ti ti-share"></i> Поділитись</button>
        </div>`;

    const nav = document.getElementById('postNav');
    nav.innerHTML = (e.prev || e.next) ? `<div class="post-nav">
        ${e.prev ? `<a href="entry.html?id=${e.prev.id}"><small>← Старіший запис</small><b>${escapeHtml(e.prev.title)}</b></a>` : '<span></span>'}
        ${e.next ? `<a class="next" href="entry.html?id=${e.next.id}"><small>Новіший запис →</small><b>${escapeHtml(e.next.title)}</b></a>` : '<span></span>'}
    </div>` : '';

    document.getElementById('postMore').innerHTML = (e.more || []).length ? `
        <div class="post-more-title">Ще з бортжурналу ${escapeHtml(carName)}</div>
        <div class="post-more">${e.more.map(m => `
            <a href="entry.html?id=${m.id}">
                <div class="pm-img">${safeImg(m.cover) ? `<img src="${escapeHtml(m.cover)}" alt="" loading="lazy" onerror="this.remove()">` : ''}</div>
                <div class="pm-b">${escapeHtml(m.title)}<span>${ENTRY_TYPES[getEntryType(m)].label} · ${timeAgo(m.timestamp)}</span></div>
            </a>`).join('')}</div>` : '';
}

async function onVote(btn) {
    if (btn.dataset.busy) return;
    if (!appState.isLoggedIn) { showToast('Щоб голосувати, потрібно увійти', 'error'); openAuthModal(); return; }
    if (entry.owner_is_me) { showToast('За свій запис голосувати не можна', 'error'); return; }
    const dir = parseInt(btn.dataset.vote, 10);
    const next = (entry.my_vote || 0) !== 0 ? 0 : dir;
    btn.dataset.busy = '1';
    try {
        const res = await api('POST', `/cars/${entry.car_id}/entries/${entry.id}/vote`, { vote: next });
        entry.score = res.score; entry.my_vote = res.my_vote;
        const old = document.querySelector('#post .vote-pill');
        if (old) old.outerHTML = votePill();
    } catch (err) { showToast(err.message, 'error'); delete btn.dataset.busy; }
}

async function share() {
    const url = location.href;
    if (navigator.share) {
        try { await navigator.share({ title: entry.title, url }); return; } catch (e) { if (e && e.name === 'AbortError') return; }
    }
    try { await navigator.clipboard.writeText(url); showToast('Посилання скопійовано'); }
    catch (e) { window.prompt('Скопіюйте посилання:', url); }
}
