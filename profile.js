// profile.js — профіль користувача. Дані з бекенду:
//   GET /users/{name}/profile (усе для сторінки одним запитом), GET /users/me, PATCH /users/me

const PROFILE_TABS = ['garage', 'service', 'activity', 'topics', 'settings'];
const TAB_PANES = {
    garage: 'tabPaneGarage', service: 'tabPaneService', activity: 'tabPaneActivity',
    topics: 'tabPaneTopics', settings: 'tabPaneSettings'
};
const LIST_LIMIT = 50;   // стільки елементів у кожній вкладці віддає сервер

let viewedUser = null;
let isOwn = false;
let activeTab = 'garage';
let profile = null;      // відповідь GET /users/{name}/profile

document.addEventListener('DOMContentLoaded', () => {
    const params = new URLSearchParams(window.location.search);
    viewedUser = params.get('user') || (appState.isLoggedIn ? appState.currentUser : null);

    const unauthBlock = document.getElementById('unauthProfileBlock');
    const authBlock = document.getElementById('authProfileBlock');

    if (!viewedUser) {
        unauthBlock.style.display = 'block';
        authBlock.style.display = 'none';
        const loginBtn = document.getElementById('unauthLoginBtn');
        if (loginBtn) loginBtn.addEventListener('click', () => openAuthModal());
        // після входу показуємо власний профіль
        document.addEventListener('autospilnota:auth', () => {
            if (appState.isLoggedIn) location.reload();
        });
        return;
    }

    unauthBlock.style.display = 'none';
    authBlock.style.display = 'block';

    isOwn = appState.isLoggedIn && appState.currentUser === viewedUser;
    const tabParam = params.get('tab');
    const tabAlias = (tabParam === 'questions' || tabParam === 'answers') ? 'activity' : tabParam;   // старі посилання ?tab=questions|answers
    activeTab = PROFILE_TABS.includes(tabAlias) ? tabAlias : 'garage';
    if (activeTab === 'settings' && !isOwn) activeTab = 'garage';

    // Вкладки перемикаємо без перезавантаження сторінки
    document.querySelectorAll('.profile-tab-btn').forEach(btn => {
        btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    // Після входу/виходу змінюється, чи це «мій» профіль
    document.addEventListener('autospilnota:auth', () => {
        const nowOwn = appState.isLoggedIn && appState.currentUser === viewedUser;
        if (nowOwn !== isOwn) location.reload();
    });

    // Вкладки списків: перехід на питання/тему/авто
    authBlock.addEventListener('click', (e) => {
        if (e.target.closest('a')) return;
        if (e.target.closest('[data-action="retry"]')) { loadProfile(); return; }
        const card = e.target.closest('[data-href]');
        if (card) window.location.href = card.dataset.href;
    });

    const saveBtn = document.getElementById('saveProfileSettingsBtn');
    if (saveBtn) saveBtn.addEventListener('click', saveSettings);

    document.getElementById('profileName').textContent = viewedUser;
    document.getElementById('profileAvatarLarge').textContent = getInitials(viewedUser);
    showTab(activeTab);
    loadProfile();
});

// ====================== ДАНІ ======================
async function loadProfile() {
    try {
        profile = await api('GET', `/users/${encodeURIComponent(viewedUser)}/profile`);
    } catch (e) {
        if (e.status === 404) {
            document.getElementById('profileName').textContent = 'Користувача не знайдено';
            document.getElementById('profileMetaRow').innerHTML = '';
            document.getElementById('profileBio').textContent = '';
            document.getElementById('profileOwnerActions').innerHTML = '';
            return;
        }
        if (!profile) {
            document.getElementById('profileBio').innerHTML =
                `${escapeHtml(e.message)} <button class="btn-red" data-action="retry" style="font-size:12px; padding:5px 12px; margin-left:8px;"><i class="ti ti-refresh"></i> Спробувати ще</button>`;
        }
        return;
    }
    renderProfile();

    // Для власного профілю налаштування беремо з /users/me (там телефон і прапорець показу без приховування)
    if (isOwn) {
        try {
            renderSettingsTab(await api('GET', '/users/me'));
        } catch (e) { /* лишаємо форму порожньою */ }
    }
}

function rankFor(reputation) {
    if (reputation >= 200) return { label: 'Майстер', icon: 'ti-trophy' };
    if (reputation >= 50) return { label: 'Досвідчений', icon: 'ti-award' };
    if (reputation >= 10) return { label: 'Учасник', icon: 'ti-user-check' };
    return { label: 'Новачок', icon: 'ti-user' };
}

// ====================== ВІДОБРАЖЕННЯ ======================
function renderProfile() {
    const u = profile.user;
    const st = profile.stats;

    paintAvatar(u.name, u.avatar);
    document.getElementById('profileName').textContent = u.name;
    document.title = `${u.name} — АвтоСпільнота`;

    const metaParts = [];
    metaParts.push(`<span><i class="ti ti-map-pin"></i> ${u.city ? escapeHtml(u.city) : 'Місто не вказане'}</span>`);
    metaParts.push(`<span><i class="ti ti-steering-wheel"></i> ${u.experience ? escapeHtml(u.experience) : 'Стаж не вказано'}</span>`);
    if (u.phone) metaParts.push(`<span><i class="ti ti-phone"></i> ${escapeHtml(u.phone)}</span>`);
    document.getElementById('profileMetaRow').innerHTML = metaParts.join('<span>·</span>');
    document.getElementById('profileBio').textContent = u.bio || 'Ще не розповів(-ла) про себе.';

    document.getElementById('pStatCars').textContent = st.cars;
    document.getElementById('pStatEntries').textContent = st.entries;
    document.getElementById('pStatQuestions').textContent = st.questions;
    document.getElementById('pStatAnswers').textContent = st.answers;
    document.getElementById('pStatTopics').textContent = st.topics;
    document.getElementById('pStatReputation').textContent = st.reputation;

    const rank = rankFor(st.reputation);
    document.getElementById('profileBadgeWrap').innerHTML = u.role === 'owner'
        ? `<span class="profile-rank-badge owner"><i class="ti ti-crown"></i> Власник · ${rank.label}</span>`
        : u.role === 'moderator'
            ? `<span class="profile-rank-badge moderator"><i class="ti ti-shield-check"></i> Модератор · ${rank.label}</span>`
            : `<span class="profile-rank-badge"><i class="ti ${rank.icon}"></i> ${rank.label}</span>`;

    document.getElementById('tabCountCars').textContent = st.cars;
    document.getElementById('tabCountEntries').textContent = st.entries;
    document.getElementById('tabCountActivity').textContent = (st.questions || 0) + (st.answers || 0);
    document.getElementById('tabCountTopics').textContent = st.topics;

    // Дії власника (тільки на своєму профілі)
    const ownerActions = document.getElementById('profileOwnerActions');
    const settingsTabBtn = document.getElementById('settingsTabBtn');
    if (isOwn) {
        ownerActions.innerHTML = `
            <button class="btn-ghost" id="profileEditBtn" style="font-size:13px; padding:7px 14px; white-space:nowrap;"><i class="ti ti-edit"></i> Редагувати</button>
            <a href="garage.html" class="btn-red" style="font-size:13px; padding:7px 14px; text-decoration:none; display:inline-flex; align-items:center; gap:5px; white-space:nowrap;">
                <i class="ti ti-car-plus"></i> Додати авто
            </a>
        `;
        settingsTabBtn.style.display = 'flex';
        document.getElementById('profileEditBtn').addEventListener('click', () => switchTab('settings'));
    } else {
        ownerActions.innerHTML = '';
        settingsTabBtn.style.display = 'none';
    }

    renderGarageTab(profile.cars, st.cars);
    renderServiceTab(profile.entries, profile.cars, st.entries);
    renderQuestionsTab(profile.questions, st.questions);
    renderAnswersTab(profile.answers, st.answers);
    renderTopicsTab(profile.topics, st.topics);
    renderAdminCard();
    renderFriendCodeCard();
    renderFollowButton();
    renderBlockReportRow();
}

function switchTab(tab) {
    if (!PROFILE_TABS.includes(tab) || (tab === 'settings' && !isOwn)) return;
    activeTab = tab;
    history.replaceState(null, '', `profile.html?user=${encodeURIComponent(viewedUser)}&tab=${tab}`);
    showTab(tab);
}

function showTab(tab) {
    document.querySelectorAll('.profile-tab-btn').forEach(btn => btn.classList.toggle('active', btn.dataset.tab === tab));
    document.querySelectorAll('.tab-pane').forEach(pane => pane.style.display = 'none');
    const pane = document.getElementById(TAB_PANES[tab]);
    if (pane) pane.style.display = 'block';
}

// Якщо елементів більше, ніж показано, пояснюємо це
function truncatedNote(total, shown) {
    return total > shown
        ? `<div class="profile-empty" style="grid-column:1/-1;">Показано останні ${shown} із ${total}</div>`
        : '';
}

// Картка персоналу: видна тільки на власному профілі власника чи модератора. Роль може прийти пізніше за профіль,
// тому картка малюється й після події autospilnota:auth.
document.addEventListener('autospilnota:auth', () => { renderAdminCard(); renderFriendCodeCard(); renderFollowButton(); renderBlockReportRow(); });

// «Поскаржитись» і «Заблокувати» на чужому профілі
async function renderBlockReportRow() {
    const old = document.getElementById('profileSafety');
    if (old) old.remove();
    const anchor = document.getElementById('profileBio');
    if (typeof profile === 'undefined' || !profile || isOwn || !appState.isLoggedIn || !anchor) return;
    let blocked = false;
    try { blocked = (await api('GET', '/blocks')).includes(viewedUser); } catch (e) { return; }
    if (document.getElementById('profileSafety')) return;
    const row = document.createElement('div');
    row.id = 'profileSafety';
    row.style.cssText = 'margin-top:10px; display:flex; gap:8px; flex-wrap:wrap;';
    const st = 'padding:6px 12px; border-radius:10px; border:1px solid var(--border-strong); background:var(--bg-card); color:var(--text-muted); cursor:pointer; font:inherit; font-size:12.5px;';
    row.innerHTML = `<button type="button" id="psReport" style="${st}"><i class="ti ti-flag"></i> Поскаржитись</button>` +
        `<button type="button" id="psBlock" style="${st}"></button>`;
    const paint = () => { row.querySelector('#psBlock').innerHTML = blocked ? '<i class="ti ti-user-check"></i> Розблокувати' : '<i class="ti ti-ban"></i> Заблокувати'; };
    paint();
    row.querySelector('#psReport').addEventListener('click', () => openReport('user', profile.user.id, viewedUser));
    row.querySelector('#psBlock').addEventListener('click', async (e) => {
        if (!blocked && !confirm(`Заблокувати ${viewedUser}? Дружбу буде розірвано, а повідомлень цієї людини в чатах ви не побачите.`)) return;
        const sbtn = e.currentTarget;
        sbtn.disabled = true;
        try {
            await api(blocked ? 'DELETE' : 'PUT', `/blocks/${encodeURIComponent(viewedUser)}`);
            blocked = !blocked;
            paint();
            showToast(blocked ? 'Користувача заблоковано' : 'Користувача розблоковано');
            renderFollowButton();
        } catch (err) { showToast(err.message, 'error'); }
        sbtn.disabled = false;
    });
    const follow = document.getElementById('profileFollow');
    (follow || anchor).insertAdjacentElement('afterend', row);
}

// «Підписатися» на автора: його публічні записи з'являться у вкладці «Підписки» гаража
async function renderFollowButton() {
    const old = document.getElementById('profileFollow');
    if (old) old.remove();
    const anchor = document.getElementById('profileBio');
    if (typeof profile === 'undefined' || !profile || isOwn || !appState.isLoggedIn || !anchor) return;
    let following = false;
    try { following = (await api('GET', '/follows')).includes(viewedUser); } catch (e) { return; }
    if (document.getElementById('profileFollow')) return;
    const btn = document.createElement('button');
    btn.id = 'profileFollow';
    btn.type = 'button';
    btn.style.cssText = 'margin-top:12px; padding:8px 16px; border-radius:10px; border:1px solid var(--red); cursor:pointer; font:inherit; font-size:13px; font-weight:600;';
    const paint = () => {
        btn.innerHTML = following ? '<i class="ti ti-check"></i> Ви підписані' : '<i class="ti ti-bell-plus"></i> Підписатися';
        btn.style.background = following ? 'var(--bg-card)' : 'var(--red)';
        btn.style.color = following ? 'var(--red)' : '#fff';
    };
    paint();
    btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
            await api(following ? 'DELETE' : 'PUT', `/follows/${encodeURIComponent(viewedUser)}`);
            following = !following;
            paint();
            showToast(following ? 'Тепер ви стежите за записами цього автора' : 'Підписку скасовано');
        } catch (e) { showToast(e.message, 'error'); }
        btn.disabled = false;
    });
    anchor.insertAdjacentElement('afterend', btn);
}

// Секретний код друга на власному профілі (бачить лише власник; за замовчуванням сховано)
async function renderFriendCodeCard() {
    const old = document.getElementById('profileFriendCode');
    if (old) old.remove();
    const anchor = document.getElementById('profileBio');
    if (typeof profile === 'undefined' || !profile || !isOwn || !appState.isLoggedIn || !anchor) return;
    let code = '';
    try { code = (await api('GET', '/friends/code')).code || ''; } catch (e) { return; }
    if (!code || document.getElementById('profileFriendCode')) return;
    const box = document.createElement('div');
    box.id = 'profileFriendCode';
    box.style.cssText = 'margin-top:14px; padding:12px 14px; border:1px solid var(--border); border-radius:12px; background:var(--bg-card);';
    box.innerHTML = `
        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            <b style="font-size:13px;"><i class="ti ti-key"></i> Ваш код друга</b>
            <span id="pfcText" style="font-family:monospace; font-size:15px; letter-spacing:.04em;">AS-••••-••••</span>
            <button type="button" id="pfcShow" style="font-size:12px; padding:4px 10px; border:1px solid var(--border); border-radius:8px; background:var(--bg); color:var(--text); cursor:pointer; font-family:inherit;">Показати</button>
            <button type="button" id="pfcCopy" style="font-size:12px; padding:4px 10px; border:1px solid var(--border); border-radius:8px; background:var(--bg); color:var(--text); cursor:pointer; font-family:inherit;">Копіювати</button>
        </div>
        <div style="font-size:11px; color:var(--text-hint); margin-top:6px;">Видно лише вам. Передайте код тому, кого хочете додати в друзі. Замінити код можна на сторінці «Друзі».</div>`;
    anchor.insertAdjacentElement('afterend', box);
    let shown = false;
    box.querySelector('#pfcShow').addEventListener('click', (e) => {
        shown = !shown;
        box.querySelector('#pfcText').textContent = shown ? code : 'AS-••••-••••';
        e.currentTarget.textContent = shown ? 'Сховати' : 'Показати';
    });
    box.querySelector('#pfcCopy').addEventListener('click', async () => {
        try {
            if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(code);
            else { const ta = document.createElement('textarea'); ta.value = code; ta.style.cssText = 'position:fixed;opacity:0;'; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); }
            showToast('Код скопійовано');
        } catch (e) { showToast('Не вдалося скопіювати', 'error'); }
    });
}

async function renderAdminCard() {
    const old = document.getElementById('profileAdminCard');
    if (old) old.remove();
    const staff = appState.role === 'owner' || appState.role === 'moderator';
    const anchor = document.getElementById('profileBio');
    if (typeof profile === 'undefined' || !profile || !isOwn || !staff || !anchor) return;

    const box = document.createElement('div');
    box.id = 'profileAdminCard';
    box.style.cssText = 'margin-top:14px; padding:12px 14px; border:1px solid var(--border); border-left:4px solid var(--red); border-radius:12px; background:var(--bg-card);';
    box.innerHTML = '<div style="font-size:12px; color:var(--text-hint);">Панель адміністратора · завантаження…</div>';
    anchor.insertAdjacentElement('afterend', box);
    try {
        const [s, d] = await Promise.all([api('GET', '/admin/stats'), api('GET', '/admin/stats/daily?days=2')]);
        const cell = (label, main, sub) => `
            <div>
                <div style="font-size:11px; color:var(--text-hint);">${label}</div>
                <div style="font-size:20px; font-weight:700; line-height:1.2;">${main}</div>
                <div style="font-size:11px; color:var(--text-hint);">${sub}</div>
            </div>`;
        const roleLabel = appState.role === 'owner' ? 'Власник' : 'Модератор';
        box.innerHTML = `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:10px;">
                <b style="font-size:14px;"><i class="ti ti-shield-lock"></i> ${roleLabel}</b>
                <a href="admin.html" class="btn-red" style="font-size:12px; padding:6px 12px; text-decoration:none; white-space:nowrap;">Адмін-панель</a>
            </div>
            <div style="display:grid; grid-template-columns:repeat(2, 1fr); gap:10px 14px;">
                ${cell('Користувачі', s.users_total, `+${s.users_24h} за добу`)}
                ${cell('Питання', s.questions_total, `+${s.questions_24h} за добу · без відповіді ${s.questions_unanswered}`)}
                ${cell('Відповіді', s.answers_total, `+${s.answers_24h} за добу`)}
                ${cell('Активні автори', d.active_24h, `за 7 днів ${d.active_7d}`)}
            </div>`;
    } catch (e) {
        box.remove();
    }
}

function renderGarageTab(cars, total) {
    const grid = document.getElementById('profileCarsGrid');
    if (!grid) return;

    if (cars.length === 0) {
        grid.innerHTML = isOwn
            ? `<a href="garage.html" class="add-tile" style="grid-column:1/-1;"><i class="ti ti-plus"></i></a>`
            : `<div class="profile-empty" style="grid-column:1/-1;">Гараж поки порожній</div>`;
        return;
    }

    grid.innerHTML = cars.map(car => `
        <div class="pcar-card" data-href="car.html?id=${car.id}">
            <div class="pcar-banner"><i class="ti ti-car"></i></div>
            <div class="pcar-body">
                <div class="pcar-title">${escapeHtml(car.make)} ${escapeHtml(car.model)}</div>
                <div class="pcar-specs">
                    <div>
                        <div class="pcar-spec-lbl">Рік</div>
                        <div class="pcar-spec-val">${car.year || '—'}</div>
                    </div>
                    <div>
                        <div class="pcar-spec-lbl">Пробіг</div>
                        <div class="pcar-spec-val">${car.mileage ? Number(car.mileage).toLocaleString('uk-UA') : '—'}</div>
                    </div>
                    <div>
                        <div class="pcar-spec-lbl">Двигун</div>
                        <div class="pcar-spec-val">${escapeHtml(car.engine_code || '—')}</div>
                    </div>
                </div>
                <div class="pcar-foot">
                    <i class="ti ti-notes"></i> ${car.entries_count || 0} записів у бортжурналі
                </div>
            </div>
        </div>
    `).join('') + truncatedNote(total, cars.length);
}

function renderServiceTab(entries, cars, total) {
    document.getElementById('userSumEntries').textContent = total + ' робіт';
    const summary = document.getElementById('logbookSummary');
    const logTitle = document.getElementById('serviceLogTitle');
    if (isOwn) {                       // власнику замість «0 ₴» показуємо справжній дашборд витрат
        if (summary) summary.style.display = 'none';
        if (logTitle) logTitle.style.display = 'block';
        loadExpenses();
    } else {                           // чужі гроші не показуємо: лише кількість записів
        const spend = document.getElementById('userSumSpend');
        if (spend && spend.closest('.logbook-metric')) spend.closest('.logbook-metric').style.display = 'none';
    }

    const list = document.getElementById('userServiceLogList');
    if (!list) return;

    if (entries.length === 0) {
        if (isOwn) {
            const href = cars.length > 0 ? `car.html?id=${cars[0].id}` : 'garage.html';
            list.innerHTML = `<a href="${href}" class="add-tile"><i class="ti ti-plus"></i></a>`;
        } else {
            list.innerHTML = `<div class="profile-empty">Бортжурнал поки порожній</div>`;
        }
        return;
    }

    list.innerHTML = entries.map(e => `
        <div class="plog-item" data-href="car.html?id=${e.car_id}">
            <div class="plog-top">
                <span class="plog-car"><i class="ti ti-car"></i> ${escapeHtml(e.car_name)}</span>
                <span class="plog-date">${timeAgo(e.timestamp)}</span>
            </div>
            <div class="plog-title">${escapeHtml(e.title)}</div>
            ${e.text ? `<div class="plog-text">${escapeHtml(e.text)}</div>` : ''}
            ${(e.tags && e.tags.length) ? `<div class="plog-tags">${e.tags.map(t => `<span class="tag">${escapeHtml(t)}</span>`).join('')}</div>` : ''}
        </div>
    `).join('') + truncatedNote(total, entries.length);
}

function renderQuestionsTab(questions, total) {
    const list = document.getElementById('profileQuestionsList');
    if (!list) return;

    if (questions.length === 0) {
        list.innerHTML = isOwn
            ? `<a href="index.html" class="add-tile"><i class="ti ti-plus"></i></a>`
            : `<div class="profile-empty">Питань ще немає</div>`;
        return;
    }

    list.innerHTML = questions.map(q => {
        const badge = q.solved
            ? `<span class="badge-solved"><i class="ti ti-check" style="font-size:11px;"></i> Вирішено</span>`
            : `<span class="badge-open">Шукаємо рішення</span>`;
        return `
            <div class="q-card" data-href="question.html?id=${q.id}">
                <div class="q-top">
                    <div class="avatar av-blue">${escapeHtml(getInitials(viewedUser))}</div>
                    <div class="q-body">
                        <div class="q-title">${escapeHtml(q.title)}</div>
                        <div class="q-meta">${timeAgo(q.timestamp)} · ${q.views || 0} переглядів</div>
                        <div class="q-tags">${q.category ? `<span class="tag">${escapeHtml(q.category)}</span>` : ''}</div>
                    </div>
                </div>
                <div class="q-footer">
                    <span class="q-stat"><i class="ti ti-message-circle"></i> ${q.answers_count || 0} відповідей</span>
                    <span class="q-stat"><i class="ti ti-thumb-up"></i> ${q.likes || 0}</span>
                    <span class="q-stat"><i class="ti ti-eye"></i> ${q.views || 0}</span>
                    ${badge}
                </div>
            </div>
        `;
    }).join('') + truncatedNote(total, questions.length);
}

function renderAnswersTab(answers, total) {
    const list = document.getElementById('profileAnswersList');
    if (!list) return;

    if (answers.length === 0) {
        list.innerHTML = isOwn
            ? `<a href="index.html" class="add-tile"><i class="ti ti-plus"></i></a>`
            : `<div class="profile-empty">Відповідей ще немає</div>`;
        return;
    }

    list.innerHTML = answers.map(a => `
        <div class="q-card" style="cursor:default;">
            <div class="q-top">
                <div class="avatar av-green">${escapeHtml(getInitials(viewedUser))}</div>
                <div class="q-body">
                    <div class="q-meta" style="margin-bottom:6px;">${timeAgo(a.timestamp)}</div>
                    <div style="font-size:14px; line-height:1.6; white-space:pre-line; word-break:break-word;">${escapeHtml(a.text)}</div>
                    <div class="answer-source">
                        <i class="ti ti-corner-down-right"></i>
                        До питання: <a href="question.html?id=${a.question_id}">${escapeHtml(a.question_title)}</a>
                    </div>
                </div>
            </div>
        </div>
    `).join('') + truncatedNote(total, answers.length);
}

function renderTopicsTab(topics, total) {
    const list = document.getElementById('profileTopicsList');
    if (!list) return;

    if (topics.length === 0) {
        list.innerHTML = isOwn
            ? `<a href="forum.html" class="add-tile"><i class="ti ti-plus"></i></a>`
            : `<div class="profile-empty">Тем ще немає</div>`;
        return;
    }

    list.innerHTML = topics.map(t => `
        <div class="plog-item" data-href="topic.html?id=${t.id}">
            <div class="plog-top">
                <span class="plog-car" style="background:var(--red-light); color:var(--red-dark);">
                    ${escapeHtml(t.category)}
                </span>
                <span class="plog-date">${timeAgo(t.timestamp)}${t.closed ? ' · 🔒' : ''}</span>
            </div>
            <div class="plog-title">${t.pinned ? '📌 ' : ''}${escapeHtml(t.title)}</div>
            ${t.text ? `<div class="plog-text">${escapeHtml(t.text.slice(0, 160))}${t.text.length > 160 ? '…' : ''}</div>` : ''}
            <div class="ptopic-stats">
                <span><i class="ti ti-message-circle"></i> ${t.posts_count || 0} відповідей</span>
                <span><i class="ti ti-eye"></i> ${t.views || 0}</span>
                <span><i class="ti ti-chevron-up"></i> ${t.score || 0}</span>
            </div>
        </div>
    `).join('') + truncatedNote(total, topics.length);
}

// ====================== НАЛАШТУВАННЯ ======================
function renderSettingsTab(me) {
    document.getElementById('editCity').value = me.city || '';
    document.getElementById('editExp').value = me.experience || '';
    document.getElementById('editPhone').value = me.phone || '';
    document.getElementById('editShowPhone').checked = !!me.show_phone;
    document.getElementById('editBio').value = me.bio || '';
}

async function saveSettings() {
    const btn = document.getElementById('saveProfileSettingsBtn');
    btn.disabled = true;
    try {
        await api('PATCH', '/users/me', {
            city: document.getElementById('editCity').value.trim(),
            experience: document.getElementById('editExp').value.trim(),
            phone: document.getElementById('editPhone').value.trim(),
            show_phone: document.getElementById('editShowPhone').checked,
            bio: document.getElementById('editBio').value.trim()
        });
        showToast('Профіль збережено');
        await loadProfile();   // оновлюємо шапку без перезавантаження сторінки
    } catch (e) {
        showToast(e.message, 'error');
    } finally {
        btn.disabled = false;
    }
}


// ====================== Аватар профілю ======================
function paintAvatar(name, avatar) {
    const el = document.getElementById('profileAvatarLarge');
    const safe = safeAvatar(avatar);
    el.textContent = safe ? '' : getInitials(name);
    el.style.backgroundImage = safe ? `url('${safe}')` : '';
    el.style.backgroundSize = 'cover';
    el.style.backgroundPosition = 'center';
    document.getElementById('avatarEditBtn').hidden = !isOwn;
    document.getElementById('avatarDelBtn').hidden = !(isOwn && safe);
}

// Стискаємо в браузері: квадрат 256×256 по центру, JPEG; сервер приймає до ~120 КБ
async function avatarFromFile(file) {
    if (!file || !/^image\//.test(file.type)) throw new Error('Оберіть файл із зображенням');
    let bmp;
    try { bmp = await createImageBitmap(file); }
    catch (e) { throw new Error('Не вдалося прочитати фото. Спробуйте JPEG або PNG'); }
    const size = 256, canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const s = Math.min(bmp.width, bmp.height);
    canvas.getContext('2d').drawImage(bmp, (bmp.width - s) / 2, (bmp.height - s) / 2, s, s, 0, 0, size, size);
    let q = 0.88, url = canvas.toDataURL('image/jpeg', q);
    while (url.length > 110000 && q > 0.35) { q -= 0.1; url = canvas.toDataURL('image/jpeg', q); }
    return url;
}

document.addEventListener('DOMContentLoaded', () => {
    const file = document.getElementById('avatarFile');
    document.getElementById('avatarEditBtn').addEventListener('click', () => file.click());
    document.getElementById('profileAvatarLarge').addEventListener('click', () => { if (isOwn) file.click(); });
    file.addEventListener('change', async () => {
        const f = file.files && file.files[0];
        file.value = '';
        if (!f) return;
        try {
            const image = await avatarFromFile(f);
            const me = await api('PUT', '/users/me/avatar', { image });
            profile.user.avatar = me.avatar;
            paintAvatar(profile.user.name, me.avatar);
            setMyAvatar(me.avatar);
            showToast('Фото профілю оновлено');
        } catch (e) { showToast(e.message || 'Не вдалося зберегти фото', 'error'); }
    });
    document.getElementById('avatarDelBtn').addEventListener('click', async () => {
        if (!confirm('Видалити фото профілю?')) return;
        try {
            await api('DELETE', '/users/me/avatar');
            profile.user.avatar = '';
            paintAvatar(profile.user.name, '');
            setMyAvatar('');
        } catch (e) { showToast(e.message, 'error'); }
    });
});

// ====================== Сервісна історія: витрати ======================
let expensesData = null;
let expCur = null;
const MONTHS_UK = ['січ', 'лют', 'бер', 'кві', 'тра', 'чер', 'лип', 'сер', 'вер', 'жов', 'лис', 'гру'];

async function loadExpenses() {
    const box = document.getElementById('expensesDash');
    if (!box) return;
    box.innerHTML = '<div class="exp-empty">Завантаження...</div>';
    try { expensesData = await api('GET', '/garage/expenses'); }
    catch (e) { box.innerHTML = `<div class="exp-empty">${escapeHtml(e.message || 'Не вдалося завантажити витрати')}</div>`; return; }
    renderExpenses();
}

function renderExpenses() {
    const box = document.getElementById('expensesDash');
    const d = expensesData;
    const addBtn = '<button type="button" class="btn-red" id="expAddBtn" style="margin-left:auto;"><i class="ti ti-plus"></i> Витрата</button>';
    if (!d.currencies.length) {
        box.innerHTML = `<div class="exp-head"><h3>Витрати на авто</h3>${addBtn}</div>
            <div class="exp-empty"><i class="ti ti-cash" style="font-size:30px;display:block;margin-bottom:8px;"></i>
            Записуйте ТО, запчастини, паливо й страховку, і тут з'явиться підсумок: скільки витрачено, на що і скільки коштує 1000 км.<br>
            <small style="color:var(--text-hint);">Суми бачите лише ви.</small></div>`;
        document.getElementById('expAddBtn').addEventListener('click', () => openExpenseModal());
        return;
    }
    if (!expCur || !d.currencies.some(c => c.currency === expCur)) expCur = d.currencies[0].currency;
    const c = d.currencies.find(x => x.currency === expCur);
    // витрати на 1000 км: за авто, де є пробіг у записах
    const withKm = c.per_car.filter(p => p.per_1000km !== null);
    const km = withKm.reduce((s, p) => s + (p.max_mileage - p.min_mileage), 0);
    const per1000 = km >= 1000 ? withKm.reduce((s, p) => s + p.total, 0) / km * 1000 : null;
    const catEntries = Object.entries(c.by_category).sort((a, b) => b[1] - a[1]);
    const maxMonth = Math.max(1, ...c.by_month.map(m => m.total));
    const items = d.items.filter(i => i.currency === expCur).slice(0, 40);

    box.innerHTML = `
        <div class="exp-head">
            <h3>Витрати на авто</h3>
            ${d.currencies.length > 1 ? d.currencies.map(x => `<button type="button" class="exp-chip${x.currency === expCur ? ' active' : ''}" data-cur="${x.currency}">${CURRENCY_SYMBOLS[x.currency] || x.currency} ${x.currency}</button>`).join('') : ''}
            ${addBtn}
        </div>
        <div class="exp-cards">
            <div class="exp-card"><b>${formatMoney(c.total, c.currency)}</b><span>Усього витрачено</span></div>
            <div class="exp-card"><b>${formatMoney(c.year_total, c.currency)}</b><span>За цей рік</span></div>
            <div class="exp-card"><b>${per1000 !== null ? formatMoney(per1000, c.currency) : '—'}</b><span>На 1000 км${per1000 === null ? ' (потрібен пробіг у 2+ записах, 1000+ км)' : ''}</span></div>
            <div class="exp-card"><b>${c.count}</b><span>Записів із сумою</span></div>
        </div>
        <div class="exp-grid">
            <div class="exp-box"><h4>На що витрачено</h4>
                ${catEntries.map(([k, v]) => { const info = EXPENSE_CATEGORIES[k] || EXPENSE_CATEGORIES.other; return `
                    <div class="exp-bar"><span>${info[0]}</span><div class="track"><div class="fill" style="width:${Math.max(3, v / c.total * 100).toFixed(1)}%; background:${info[1]};"></div></div><b>${formatMoney(v, c.currency)}</b></div>`; }).join('')}
            </div>
            <div class="exp-box"><h4>Останні 12 місяців</h4>
                <div class="exp-months">${c.by_month.map(m => `
                    <div class="col" title="${m.month}: ${formatMoney(m.total, c.currency)}"><div class="bar" style="height:${(m.total / maxMonth * 100).toFixed(1)}%;${m.total ? '' : 'opacity:.2;'}"></div><span class="lbl">${MONTHS_UK[parseInt(m.month.slice(5), 10) - 1]}</span></div>`).join('')}
                </div>
            </div>
        </div>
        <div class="exp-box" style="margin-bottom:16px; overflow-x:auto;"><h4>За авто</h4>
            <table class="exp-table"><tr><th>Авто</th><th class="n">Витрачено</th><th class="n hide-sm">Записів</th><th class="n">Пробіг</th><th class="n">На 1000 км</th></tr>
            ${c.per_car.map(p => `<tr><td><a href="car.html?id=${p.car_id}" style="color:inherit;">${escapeHtml(p.name)}</a></td><td class="n"><b>${formatMoney(p.total, c.currency)}</b></td><td class="n hide-sm">${p.count}</td>
                <td class="n">${p.min_mileage !== null ? `${p.min_mileage.toLocaleString('uk-UA')}–${p.max_mileage.toLocaleString('uk-UA')} км` : '—'}</td>
                <td class="n">${p.per_1000km !== null ? formatMoney(p.per_1000km, c.currency) : '—'}</td></tr>`).join('')}
            </table>
        </div>
        <div class="exp-box" style="margin-bottom:6px;"><h4>Останні витрати</h4>
            ${items.map(i => { const info = EXPENSE_CATEGORIES[i.category] || null; return `
                <div class="exp-item">
                    <span style="color:var(--text-hint);font-size:12px;">${new Date(i.when).toLocaleDateString('uk-UA', { day: '2-digit', month: '2-digit', year: '2-digit' })}</span>
                    <div class="t">${i.expense_only ? `<b>${escapeHtml(i.title)}</b>` : `<a href="entry.html?id=${i.id}" style="color:inherit;"><b>${escapeHtml(i.title)}</b></a>`}
                        <small>${escapeHtml(i.car_name)}${info ? ' · ' + info[0] : ''}${i.mileage !== null ? ' · ' + i.mileage.toLocaleString('uk-UA') + ' км' : ''}</small></div>
                    <b style="white-space:nowrap;">${formatMoney(i.cost, i.currency)}</b>
                    ${i.expense_only ? `<button type="button" class="del" data-del="${i.id}" data-car="${i.car_id}" title="Видалити витрату" aria-label="Видалити витрату"><i class="ti ti-trash"></i></button>` : '<span></span>'}
                </div>`; }).join('')}
        </div>`;
    document.getElementById('expAddBtn').addEventListener('click', () => openExpenseModal());
    box.querySelectorAll('[data-cur]').forEach(b => b.addEventListener('click', () => { expCur = b.dataset.cur; renderExpenses(); }));
    box.querySelectorAll('[data-del]').forEach(b => b.addEventListener('click', async () => {
        if (!confirm('Видалити цю витрату?')) return;
        try { await api('DELETE', `/cars/${b.dataset.car}/entries/${b.dataset.del}`); showToast('Витрату видалено'); loadExpenses(); }
        catch (e) { showToast(e.message, 'error'); }
    }));
}

function openExpenseModal() {
    const cars = (profile && profile.cars) || [];
    if (!cars.length) { showToast('Спершу додайте авто в гаражі', 'error'); window.location.href = 'garage.html'; return; }
    const today = new Date(); const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
    const f = 'width:100%; padding:10px 12px; border:1px solid var(--border-strong); border-radius:10px; background:var(--bg); color:var(--text); font:inherit; font-size:14px; margin-bottom:8px;';
    const ov = document.createElement('div');
    ov.className = 'rp-ov';
    ov.innerHTML = `<div class="rp-modal" role="dialog" aria-modal="true" aria-label="Нова витрата">
        <h3>Нова витрата</h3><div class="rp-sub">Це лише запис для вашої статистики: у стрічці гаража його не буде.</div>
        <select id="xCar" style="${f}">${cars.map(c => `<option value="${c.id}">${escapeHtml(c.make + ' ' + c.model)}</option>`).join('')}</select>
        <input id="xTitle" maxlength="200" placeholder="На що (наприклад, заправка, ТО, шини)" style="${f}">
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px;">
            <input id="xCost" type="number" min="0" step="0.01" inputmode="decimal" placeholder="Сума" style="${f}">
            <select id="xCur" style="${f}">${Object.keys(CURRENCY_SYMBOLS).map(k => `<option value="${k}"${k === (expCur || 'UAH') ? ' selected' : ''}>${CURRENCY_SYMBOLS[k]} ${k}</option>`).join('')}</select>
            <select id="xCat" style="${f}">${Object.entries(EXPENSE_CATEGORIES).map(([k, v]) => `<option value="${k}">${v[0]}</option>`).join('')}</select>
            <input id="xDate" type="date" value="${iso}" max="${iso}" style="${f}">
        </div>
        <input id="xKm" type="number" min="0" step="1" inputmode="numeric" placeholder="Пробіг, км (необов'язково)" style="${f}">
        <div class="rp-err" hidden></div>
        <div class="rp-actions"><button type="button" class="rp-cancel">Скасувати</button><button type="button" class="rp-send">Зберегти</button></div></div>`;
    const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    ov.addEventListener('mousedown', (e) => { if (e.target === ov) close(); });
    ov.querySelector('.rp-cancel').addEventListener('click', close);
    ov.querySelector('.rp-send').addEventListener('click', async (e) => {
        const btn = e.currentTarget, err = ov.querySelector('.rp-err'), v = (id) => ov.querySelector('#' + id).value.trim();
        err.hidden = true;
        const cost = Number(v('xCost').replace(',', '.'));
        if (!v('xTitle')) { err.textContent = 'Напишіть, на що витрачено'; err.hidden = false; return; }
        if (v('xCost') === '' || !isFinite(cost) || cost < 0) { err.textContent = 'Вкажіть суму числом'; err.hidden = false; return; }
        const body = { type: 'repair', title: v('xTitle'), text: '', cost, currency: v('xCur'), category: v('xCat'), expense_only: true };
        if (v('xKm') !== '') body.mileage = parseInt(v('xKm'), 10);
        if (v('xDate')) body.spent_at = new Date(v('xDate') + 'T12:00:00').getTime();
        btn.disabled = true;
        try { await api('POST', `/cars/${v('xCar')}/entries`, body); close(); showToast('Витрату додано'); loadExpenses(); }
        catch (ex) { err.textContent = ex.message || 'Не вдалося зберегти'; err.hidden = false; btn.disabled = false; }
    });
    document.body.appendChild(ov);
    ov.querySelector('#xTitle').focus();
}
