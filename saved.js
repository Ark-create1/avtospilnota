// Сторінка «Збережене»: усі закладки користувача з вкладками за категоріями.
// Дані з бекенду: GET /bookmarks?kind=&media=&limit=&offset= (повертає items, total і counts для вкладок).
// Фото й відео це не окремі типи, а ознака матеріалу (тема, допис, запис гаража із зображенням чи YouTube).

const SAVED_PAGE_SIZE = 30;

const SAVED_TABS = [
    { id: 'all',      label: 'Усе' },
    { id: 'question', label: 'Питання',  kind: 'question' },
    { id: 'answer',   label: 'Відповіді', kind: 'answer' },
    { id: 'topic',    label: 'Теми',     kind: 'topic' },
    { id: 'post',     label: 'Дописи',   kind: 'post' },
    { id: 'photo',    label: 'Фото',     media: 'photo' },
    { id: 'video',    label: 'Відео',    media: 'video' },
    { id: 'entry',    label: 'Гараж',    kind: 'entry' },
    { id: 'car',      label: 'Авто',     kind: 'car' },
    { id: 'master',   label: 'СТО',      kind: 'master' }
];

const SAVED_KIND = {
    question: { icon: 'ti-help-circle',    label: 'Питання' },
    answer:   { icon: 'ti-message-circle', label: 'Відповідь' },
    topic:    { icon: 'ti-messages',       label: 'Тема форуму' },
    post:     { icon: 'ti-message-2',      label: 'Допис у темі' },
    car:      { icon: 'ti-car',            label: 'Авто' },
    entry:    { icon: 'ti-tool',           label: 'Запис гаража' },
    master:   { icon: 'ti-map-pin',        label: 'СТО' }
};

let savedTab = 'all';
let savedCounts = {};
let savedItems = [];
let savedTotal = 0;
let savedLoading = false;

function savedTabFromUrl() {
    const t = new URLSearchParams(location.search).get('tab');
    return SAVED_TABS.some(x => x.id === t) ? t : 'all';
}

function savedQuery(offset) {
    const tab = SAVED_TABS.find(t => t.id === savedTab) || SAVED_TABS[0];
    const q = new URLSearchParams({ limit: String(SAVED_PAGE_SIZE), offset: String(offset) });
    if (tab.kind) q.set('kind', tab.kind);
    if (tab.media) q.set('media', tab.media);
    return '/bookmarks?' + q.toString();
}

function renderSavedTabs() {
    const box = document.getElementById('savedTabs');
    box.innerHTML = SAVED_TABS.map(t => {
        const n = savedCounts[t.id] ?? 0;
        return `<button type="button" role="tab" class="saved-tab${t.id === savedTab ? ' active' : ''}${n === 0 ? ' zero' : ''}" data-tab="${t.id}" aria-selected="${t.id === savedTab}">${t.label} <span class="n">${n}</span></button>`;
    }).join('');
    document.getElementById('savedTotal').textContent = savedCounts.all ? `всього ${savedCounts.all}` : '';
}

function safeThumb(src) {
    // мініатюра приходить із бази: пропускаємо лише http(s) та вбудовані зображення
    return /^(https?:\/\/|data:image\/)/i.test(src || '') ? src : '';
}

function savedCardHtml(it) {
    const info = SAVED_KIND[it.kind] || { icon: 'ti-bookmark', label: it.kind };
    const thumb = safeThumb(it.thumb);
    const media = thumb
        ? `<img src="${escapeHtml(thumb)}" alt="" loading="lazy" onerror="this.remove()">`
        : `<i class="ti ${info.icon}"></i>`;
    const play = it.video ? `<span class="play"><i class="ti ti-player-play-filled"></i> відео</span>` : '';
    const flags = [it.photo ? 'фото' : '', it.video ? 'відео' : ''].filter(Boolean).join(' · ');
    const meta = [it.author, it.timestamp ? timeAgo(it.timestamp) : '', `збережено ${timeAgo(it.saved_at)}`].filter(Boolean).join(' · ');
    return `
        <article class="saved-card" data-kind="${it.kind}" data-id="${it.item_id}">
            <a class="saved-media" href="${escapeHtml(it.url)}" tabindex="-1" aria-hidden="true">${media}${play}</a>
            <div class="saved-body">
                <div class="saved-type"><i class="ti ${info.icon}"></i> ${info.label}${it.tag ? ' · ' + escapeHtml(it.tag) : ''}${flags ? ' · ' + flags : ''}</div>
                <a class="saved-item-title" href="${escapeHtml(it.url)}">${escapeHtml(it.title)}</a>
                ${it.snippet ? `<div class="saved-snippet">${escapeHtml(it.snippet)}</div>` : ''}
                <div class="saved-meta">${escapeHtml(meta)}</div>
            </div>
            ${bmBtn(it.kind, it.item_id)}
        </article>`;
}

function renderSavedList() {
    const list = document.getElementById('savedList');
    const more = document.getElementById('savedMore');
    if (!savedItems.length) {
        const tab = SAVED_TABS.find(t => t.id === savedTab);
        const empty = savedTab === 'all'
            ? 'Тут буде все, що ви збережете: питання, відповіді, теми, фото, відео, авто та СТО.<br>Натискайте закладку <i class="ti ti-bookmark" style="display:inline; font-size:inherit; margin:0;"></i> на будь-якому матеріалі.'
            : `У розділі «${escapeHtml(tab.label)}» поки порожньо.`;
        list.innerHTML = `<div class="saved-empty"><i class="ti ti-bookmark"></i>${empty}</div>`;
        more.style.display = 'none';
        return;
    }
    list.innerHTML = savedItems.map(savedCardHtml).join('');
    more.style.display = savedItems.length < savedTotal ? 'block' : 'none';
}

function renderSavedLoggedOut() {
    document.getElementById('savedTabs').innerHTML = '';
    document.getElementById('savedTotal').textContent = '';
    document.getElementById('savedMore').style.display = 'none';
    document.getElementById('savedList').innerHTML = `
        <div class="saved-empty"><i class="ti ti-lock"></i>
            Увійдіть, щоб бачити збережене.<br>
            <button type="button" class="btn-red" id="savedLoginBtn" style="margin-top:14px;">Увійти</button>
        </div>`;
}

async function loadSaved(append) {
    if (savedLoading) return;
    if (!appState.isLoggedIn) { renderSavedLoggedOut(); return; }
    savedLoading = true;
    try {
        const offset = append ? savedItems.length : 0;
        const res = await api('GET', savedQuery(offset));
        savedItems = append ? savedItems.concat(res.items) : res.items;
        savedTotal = res.total;
        savedCounts = res.counts;
        renderSavedTabs();
        renderSavedList();
    } catch (e) {
        document.getElementById('savedList').innerHTML =
            `<div class="saved-empty"><i class="ti ti-alert-circle"></i>${escapeHtml(e.message || 'Не вдалося завантажити')}<br><button type="button" class="btn-ghost" id="savedRetry" style="margin-top:12px;">Спробувати ще раз</button></div>`;
    } finally {
        savedLoading = false;
    }
}

function setSavedTab(id) {
    savedTab = id;
    const url = new URL(location.href);
    if (id === 'all') url.searchParams.delete('tab'); else url.searchParams.set('tab', id);
    history.replaceState(null, '', url);
    savedItems = [];
    renderSavedTabs();
    loadSaved(false);
}

document.addEventListener('DOMContentLoaded', () => {
    savedTab = savedTabFromUrl();

    document.getElementById('savedTabs').addEventListener('click', (e) => {
        const b = e.target.closest('.saved-tab');
        if (b && b.dataset.tab !== savedTab) setSavedTab(b.dataset.tab);
    });
    document.getElementById('savedMore').addEventListener('click', () => loadSaved(true));
    document.getElementById('savedList').addEventListener('click', (e) => {
        if (e.target.closest('#savedLoginBtn')) openAuthModal();
        if (e.target.closest('#savedRetry')) loadSaved(false);
    });

    // Прибране зі збереженого лишається на екрані приглушеним: його можна одразу повернути тим самим тапом.
    // З вкладки воно зникне при наступному оновленні списку.
    document.addEventListener('autospilnota:bookmark', (e) => {
        const d = e.detail || {};
        const card = document.querySelector(`.saved-card[data-kind="${d.kind}"][data-id="${d.id}"]`);
        if (card) card.classList.toggle('removed', !d.saved);
    });

    // Вхід/вихід змінює дані; перший виклик робить подія auth після перевірки токена
    document.addEventListener('autospilnota:auth', () => { savedItems = []; loadSaved(false); });
    if (appState.isLoggedIn) loadSaved(false); else renderSavedLoggedOut();
});
