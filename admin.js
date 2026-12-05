/* Адмінка. Окрема сторінка: нічого з цього коду не підключається на публічних сторінках.
   Безпека тут лише на сервері (роль перевіряється в API); інтерфейс просто ховає зайве.
   Із main.js використовуємо тільки спільне: api(), escapeHtml(), showToast(), getToken(), openAuthModal(). */
(function () {
    'use strict';

    const root = document.getElementById('adminRoot');
    let me = null;
    let tab = 'stats';
    let userSearchTimer = null;

    const ROLE_LABEL = { owner: 'Власник', moderator: 'Модератор', user: 'Користувач' };
    const KIND_LABEL = { question: 'Питання', answer: 'Відповіді', topic: 'Теми', post: 'Відповіді в темах', chat: 'Чат' };
    const ACTION_LABEL = { ban: 'Блокування', unban: 'Розблокування', set_role: 'Зміна ролі', delete: 'Видалення',
        report_resolved: 'Скаргу розглянуто', report_dismissed: 'Скаргу відхилено', room_create: 'Кімнату створено', room_update: 'Кімнату змінено', room_delete: 'Кімнату видалено', room_order: 'Порядок кімнат' };

    const fmt = ts => ts ? new Date(ts).toLocaleString('uk-UA', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
    const isOwner = () => me && me.role === 'owner';

    function gate(title, text, withLogin) {
        root.innerHTML = `
            <div class="adm-card" style="text-align:center; padding:40px 20px;">
                <div style="font-size:18px; font-weight:700; margin-bottom:8px;">${escapeHtml(title)}</div>
                <div style="color:var(--text-muted); font-size:14px; margin-bottom:16px;">${escapeHtml(text)}</div>
                ${withLogin ? '<button class="btn-red" id="admLoginBtn">Увійти</button>' : '<a class="btn-ghost" href="index.html" style="display:inline-block; text-decoration:none;">На головну</a>'}
            </div>`;
        const b = document.getElementById('admLoginBtn');
        if (b) b.addEventListener('click', () => openAuthModal());
    }

    async function init() {
        if (!getToken()) return gate('Потрібен вхід', 'Увійдіть в акаунт власника або модератора.', true);
        try {
            me = await api('GET', '/auth/me');
        } catch (e) {
            return gate('Не вдалося перевірити доступ', e.message, false);
        }
        if (me.role !== 'owner' && me.role !== 'moderator') {
            return gate('Немає доступу', 'Ця сторінка лише для модераторів сайту.', false);
        }
        shell();
        show('stats');
    }

    function shell() {
        const tabs = [['stats', 'Статистика'], ['users', 'Користувачі'], ['content', 'Контент']];
        tabs.splice(2, 0, ['reports', 'Скарги']);
        if (isOwner()) tabs.push(['rooms', 'Кімнати чату'], ['audit', 'Журнал']);
        root.innerHTML = `
            <div class="adm-head">
                <h1 class="adm-title">Адмінка</h1>
                <span class="adm-badge ${me.role}">${escapeHtml(ROLE_LABEL[me.role])}</span>
            </div>
            <div class="adm-tabs" id="admTabs">
                ${tabs.map(([k, l]) => `<button type="button" class="adm-tab" data-tab="${k}">${l}</button>`).join('')}
            </div>
            <div id="admPanel"></div>`;
        document.getElementById('admTabs').addEventListener('click', e => {
            const b = e.target.closest('.adm-tab');
            if (b) show(b.dataset.tab);
        });
        document.getElementById('admPanel').addEventListener('click', onPanelClick);
        document.getElementById('admPanel').addEventListener('change', onPanelChange);
        document.getElementById('admPanel').addEventListener('input', onPanelInput);
    }

    function show(name) {
        tab = name;
        document.querySelectorAll('.adm-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
        if (name === 'stats') loadStats();
        else if (name === 'users') loadUsers('');
        else if (name === 'content') loadContent('question');
        else if (name === 'reports') loadReports();
        else if (name === 'rooms') loadRooms();
        else if (name === 'audit') loadAudit();
    }

    const panel = () => document.getElementById('admPanel');
    function loading() { panel().innerHTML = '<div class="adm-muted">Завантаження…</div>'; }
    function failed(e) { panel().innerHTML = `<div class="adm-card adm-muted">${escapeHtml(e.message || 'Помилка')}</div>`; }

    // ---------- Статистика ----------
    // Стовпчикова діаграма на SVG без бібліотек: кожен стовпчик це один день, підказка (title) показує дату й число.
    function dailyCard(title, rows, key) {
        const vals = rows.map(r => r[key]);
        const total = vals.reduce((a, b) => a + b, 0);
        const max = Math.max(1, ...vals);
        const W = 280, H = 56, gap = 3, bw = (W - gap * (vals.length - 1)) / vals.length;
        const bars = vals.map((v, i) => {
            const h = Math.max(v ? 3 : 1, Math.round((v / max) * (H - 4)));
            return `<rect x="${(i * (bw + gap)).toFixed(1)}" y="${H - h}" width="${bw.toFixed(1)}" height="${h}" rx="2" fill="${v ? 'var(--red)' : 'var(--border)'}"><title>${rows[i].date}: ${v}</title></rect>`;
        }).join('');
        const fmt = (iso) => iso.slice(8, 10) + '.' + iso.slice(5, 7);
        return `
            <div class="adm-card">
                <div class="adm-muted" style="font-size:12px;">${title}</div>
                <div class="adm-num">${total}</div>
                <svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="${title}: ${total} за період">${bars}</svg>
                <div class="adm-muted" style="font-size:11px; display:flex; justify-content:space-between; margin-top:2px;"><span>${fmt(rows[0].date)}</span><span>${fmt(rows[rows.length - 1].date)}</span></div>
            </div>`;
    }

    async function loadStats() {
        loading();
        try {
            const [s, d] = await Promise.all([api('GET', '/admin/stats'), api('GET', '/admin/stats/daily?days=14')]);
            const card = (title, main, rows) => `
                <div class="adm-card">
                    <div class="adm-muted" style="font-size:12px;">${title}</div>
                    <div class="adm-num">${main}</div>
                    <div class="adm-muted" style="font-size:12px;">${rows.join(' · ')}</div>
                </div>`;
            const cats = s.top_categories.length
                ? s.top_categories.map(c => `<div class="adm-row"><span>${escapeHtml(c.category)}</span><b>${c.count}</b></div>`).join('')
                : '<div class="adm-muted">Поки немає питань</div>';
            panel().innerHTML = `
                <div class="adm-grid">
                    ${card('Користувачі', s.users_total, [`+${s.users_24h} за добу`, `+${s.users_7d} за тиждень`, `заблоковано ${s.banned}`])}
                    ${card('Питання', s.questions_total, [`+${s.questions_24h} за добу`, `без відповіді ${s.questions_unanswered}`])}
                    ${card('Відповіді', s.answers_total, [`+${s.answers_24h} за добу`])}
                    ${card('Теми форуму', s.topics_total, [`+${s.topics_24h} за добу`, `повідомлень ${s.posts_total}`])}
                    ${card('Чат', s.chat_total, [`+${s.chat_24h} за добу`])}
                    ${card('Гараж', s.cars_total, [`записів ${s.entries_total}`, `СТО на мапі ${s.masters_total}`])}
                    ${card('Активні автори', d.active_24h, [`за добу`, `за 7 днів ${d.active_7d}`])}
                </div>
                <div class="adm-muted" style="font-size:12px; margin:14px 0 6px;">Динаміка за 14 днів (дні за UTC, остання колонка це сьогодні)</div>
                <div class="adm-grid">
                    ${dailyCard('Нові користувачі', d.days, 'users')}
                    ${dailyCard('Нові питання', d.days, 'questions')}
                    ${dailyCard('Нові відповіді', d.days, 'answers')}
                    ${dailyCard('Нові теми', d.days, 'topics')}
                    ${dailyCard('Повідомлень у чаті', d.days, 'chat')}
                </div>
                <div class="adm-card" style="margin-top:12px;">
                    <div class="adm-muted" style="font-size:12px; margin-bottom:6px;">Популярні категорії питань</div>
                    ${cats}
                </div>`;
        } catch (e) { failed(e); }
    }

    // ---------- Користувачі ----------
    function canBan(u) {
        return u.id !== me.id && u.role !== 'owner' && (isOwner() || u.role === 'user');
    }
    function canSetRole(u) {
        return isOwner() && u.id !== me.id && u.role !== 'owner';
    }

    function userRow(u) {
        const email = isOwner() ? `<div class="adm-muted" style="font-size:12px;">${escapeHtml(u.email)}</div>` : '';
        const roleSel = canSetRole(u)
            ? `<select data-act="role" data-id="${u.id}" class="adm-select">
                   <option value="user"${u.role === 'user' ? ' selected' : ''}>Користувач</option>
                   <option value="moderator"${u.role === 'moderator' ? ' selected' : ''}>Модератор</option>
               </select>`
            : `<span class="adm-badge ${u.role}">${escapeHtml(ROLE_LABEL[u.role] || u.role)}</span>`;
        const ban = !canBan(u) ? '' : (u.is_banned
            ? `<button type="button" class="btn-ghost adm-btn" data-act="unban" data-id="${u.id}">Розблокувати</button>`
            : `<button type="button" class="btn-ghost adm-btn adm-danger" data-act="ban" data-id="${u.id}">Заблокувати</button>`);
        return `
            <div class="adm-card adm-user">
                <div style="min-width:0; flex:1;">
                    <div><a href="profile.html?user=${encodeURIComponent(u.name)}" style="font-weight:600; color:inherit;">${escapeHtml(u.name)}</a>
                        ${u.is_banned ? '<span class="adm-badge banned">заблоковано</span>' : ''}</div>
                    ${email}
                    <div class="adm-muted" style="font-size:12px;">id ${u.id} · з ${fmt(u.created_at)}</div>
                </div>
                <div class="adm-actions">${roleSel}${ban}</div>
            </div>`;
    }

    async function loadUsers(search) {
        const p = panel();
        if (!document.getElementById('admUserSearch')) {
            p.innerHTML = `
                <input type="search" id="admUserSearch" class="adm-input" placeholder="${isOwner() ? 'Пошук за іменем або email' : 'Пошук за іменем'}" autocomplete="off">
                <div id="admUserList" style="margin-top:10px;"></div>`;
        }
        const list = document.getElementById('admUserList');
        try {
            const users = await api('GET', '/admin/users?limit=100&search=' + encodeURIComponent(search));
            list.innerHTML = users.length ? users.map(userRow).join('') : '<div class="adm-muted">Нікого не знайдено</div>';
        } catch (e) { list.innerHTML = `<div class="adm-muted">${escapeHtml(e.message)}</div>`; }
    }

    // ---------- Контент ----------
    async function loadContent(kind) {
        panel().innerHTML = `
            <select id="admKind" class="adm-select" style="margin-bottom:10px;">
                ${Object.entries(KIND_LABEL).map(([k, l]) => `<option value="${k}"${k === kind ? ' selected' : ''}>${l}</option>`).join('')}
            </select>
            <div id="admContentList"><div class="adm-muted">Завантаження…</div></div>`;
        const list = document.getElementById('admContentList');
        try {
            const items = await api('GET', '/admin/recent?limit=40&kind=' + encodeURIComponent(kind));
            list.innerHTML = items.length ? items.map(it => `
                <div class="adm-card adm-user">
                    <div style="min-width:0; flex:1;">
                        ${it.title ? `<div style="font-weight:600;">${escapeHtml(it.title)}</div>` : ''}
                        <div style="font-size:13px; white-space:pre-wrap; word-break:break-word;">${escapeHtml(it.text)}</div>
                        <div class="adm-muted" style="font-size:12px; margin-top:4px;">${escapeHtml(it.author)} · ${fmt(it.timestamp)} · id ${it.id}</div>
                    </div>
                    <div class="adm-actions">
                        <button type="button" class="btn-ghost adm-btn adm-danger" data-act="delete" data-kind="${it.kind}" data-id="${it.id}">Видалити</button>
                    </div>
                </div>`).join('') : '<div class="adm-muted">Порожньо</div>';
        } catch (e) { list.innerHTML = `<div class="adm-muted">${escapeHtml(e.message)}</div>`; }
    }

    // ---------- Скарги ----------
    const REASON = { spam: 'Спам', abuse: 'Образи', illegal: 'Незаконне', misinfo: 'Хибна порада', other: 'Інше' };
    const KIND = { question: 'питання', answer: 'відповідь', topic: 'тема', post: 'допис', chat: 'повідомлення чату', entry: 'запис гаража', master: 'СТО', car: 'авто', user: 'користувач' };
    const DELETABLE = ['question', 'answer', 'topic', 'post', 'chat', 'entry', 'master'];
    let reportsView = 'open';

    async function loadReports() {
        loading();
        try {
            const list = await api('GET', `/admin/reports?status=${reportsView}`);
            const sw = `<div class="adm-actions" style="margin-bottom:10px;">
                <button type="button" class="btn-ghost adm-btn" data-act="rp-view" data-view="open"${reportsView === 'open' ? ' disabled' : ''}>Відкриті</button>
                <button type="button" class="btn-ghost adm-btn" data-act="rp-view" data-view="closed"${reportsView === 'closed' ? ' disabled' : ''}>Закриті</button></div>`;
            if (!list.length) { panel().innerHTML = sw + '<div class="adm-card adm-muted">Скарг немає.</div>'; return; }
            panel().innerHTML = sw + list.map(r => {
                const open = r.status === 'open';
                return `<div class="adm-card">
                    <div style="font-size:12px;" class="adm-muted">${escapeHtml(KIND[r.kind] || r.kind)} #${r.item_id} · ${escapeHtml(REASON[r.reason] || r.reason)} · ${timeAgo(r.created_at)}${r.same_target > 1 && open ? ` · <b>скарг на це: ${r.same_target}</b>` : ''}</div>
                    <div style="font-size:14px; margin:6px 0; white-space:pre-line; word-break:break-word;">${escapeHtml(r.snippet || '(порожньо)')}</div>
                    <div style="font-size:12.5px;" class="adm-muted">Автор: <b>${escapeHtml(r.author || '—')}</b> · скаржиться: ${escapeHtml(r.reporter)}</div>
                    ${r.note ? `<div style="font-size:13px; margin-top:6px;">«${escapeHtml(r.note)}»</div>` : ''}
                    ${open ? `<div class="adm-actions" style="margin-top:10px;">
                        ${r.link ? `<a class="btn-ghost adm-btn" href="${escapeHtml(r.link)}" target="_blank" rel="noopener">Відкрити</a>` : ''}
                        ${DELETABLE.includes(r.kind) ? `<button type="button" class="btn-ghost adm-btn adm-danger" data-act="rp-delete" data-id="${r.id}" data-kind="${r.kind}" data-item="${r.item_id}">Видалити контент</button>` : ''}
                        <button type="button" class="btn-ghost adm-btn" data-act="rp-resolve" data-id="${r.id}" data-res="resolved">Розглянуто</button>
                        <button type="button" class="btn-ghost adm-btn" data-act="rp-resolve" data-id="${r.id}" data-res="dismissed">Відхилити</button>
                    </div>` : `<div style="font-size:12px; margin-top:6px;" class="adm-muted">${r.status === 'resolved' ? 'Розглянуто' : 'Відхилено'}: ${escapeHtml(r.resolved_by || '')}</div>`}
                </div>`;
            }).join('');
        } catch (e) { failed(e); }
    }

    async function onReportAction(act, b) {
        if (act === 'rp-view') { reportsView = b.dataset.view; return loadReports(); }
        if (act === 'rp-resolve') {
            await api('POST', `/admin/reports/${b.dataset.id}/resolve`, { resolution: b.dataset.res });
            showToast('Готово');
        } else if (act === 'rp-delete') {
            if (!confirm('Видалити цей контент? Скаргу буде закрито як розглянуту.')) return;
            try { await api('DELETE', `/admin/content/${b.dataset.kind}/${b.dataset.item}`); }
            catch (e) { if (!/Не знайдено/.test(e.message || '')) throw e; }   // уже видалено: просто закриваємо скаргу
            await api('POST', `/admin/reports/${b.dataset.id}/resolve`, { resolution: 'resolved' });
            showToast('Контент видалено');
        }
        loadReports();
    }

    // ---------- Кімнати чату (лише власник; те саме, що робив tools.chat_rooms у консолі) ----------
    let roomList = [];
    const val = (sel) => (document.querySelector(sel) || {}).value || '';

    function roomCard(r, i, n) {
        const s = escapeHtml(r.slug);
        return `
            <div class="adm-card" data-room-card="${s}">
                <div class="adm-muted" style="font-size:12px; margin-bottom:6px;">ключ: <b>${s}</b> · <i class="ti ${escapeHtml(r.icon)}"></i></div>
                <input class="adm-input" data-f="title" value="${escapeHtml(r.title)}" maxlength="60" placeholder="Назва" style="margin-bottom:6px;">
                <input class="adm-input" data-f="description" value="${escapeHtml(r.description)}" maxlength="200" placeholder="Опис" style="margin-bottom:6px;">
                <input class="adm-input" data-f="icon" value="${escapeHtml(r.icon)}" maxlength="40" placeholder="Іконка Tabler, напр. ti-car" style="margin-bottom:6px;">
                <label style="font-size:13px; display:flex; gap:6px; align-items:center; margin-bottom:8px;">
                    <input type="checkbox" data-f="read_only"${r.read_only ? ' checked' : ''}> Лише читання (пишуть тільки модератори)
                </label>
                <div class="adm-actions">
                    <button type="button" class="btn-ghost adm-btn" data-act="room-save" data-slug="${s}">Зберегти</button>
                    <button type="button" class="btn-ghost adm-btn" data-act="room-up" data-slug="${s}"${i === 0 ? ' disabled' : ''}>↑</button>
                    <button type="button" class="btn-ghost adm-btn" data-act="room-down" data-slug="${s}"${i === n - 1 ? ' disabled' : ''}>↓</button>
                    <button type="button" class="btn-ghost adm-btn adm-danger" data-act="room-del" data-slug="${s}">Видалити</button>
                </div>
            </div>`;
    }

    async function loadRooms() {
        loading();
        try {
            roomList = await api('GET', '/chat/rooms');
            panel().innerHTML = `
                <div class="adm-card">
                    <div style="font-weight:600; margin-bottom:6px;">Нова кімната</div>
                    <input class="adm-input" id="nrSlug" maxlength="39" placeholder="Ключ латиницею (a-z, 0-9, дефіс), напр. mercedes" style="margin-bottom:6px;">
                    <input class="adm-input" id="nrTitle" maxlength="60" placeholder="Назва" style="margin-bottom:6px;">
                    <input class="adm-input" id="nrDesc" maxlength="200" placeholder="Опис (необов'язково)" style="margin-bottom:6px;">
                    <input class="adm-input" id="nrIcon" maxlength="40" placeholder="Іконка Tabler (необов'язково), напр. ti-car" style="margin-bottom:6px;">
                    <label style="font-size:13px; display:flex; gap:6px; align-items:center; margin-bottom:8px;"><input type="checkbox" id="nrRo"> Лише читання</label>
                    <button type="button" class="btn-red adm-btn" data-act="room-add">Додати кімнату</button>
                </div>
                ${roomList.map((r, i) => roomCard(r, i, roomList.length)).join('')}`;
        } catch (e) { failed(e); }
    }

    async function onRoomAction(act, slug, btn) {
        if (act === 'room-add') {
            await api('POST', '/admin/rooms', {
                slug: val('#nrSlug').trim(), title: val('#nrTitle').trim(), description: val('#nrDesc').trim(),
                icon: val('#nrIcon').trim() || 'ti-hash', read_only: !!(document.getElementById('nrRo') || {}).checked,
            });
            showToast('Кімнату додано');
        } else if (act === 'room-save') {
            const card = btn.closest('[data-room-card]');
            const f = (k) => card.querySelector(`[data-f="${k}"]`);
            await api('PATCH', `/admin/rooms/${encodeURIComponent(slug)}`, {
                title: f('title').value.trim(), description: f('description').value.trim(),
                icon: f('icon').value.trim() || 'ti-hash', read_only: f('read_only').checked,
            });
            showToast('Збережено');
        } else if (act === 'room-up' || act === 'room-down') {
            const slugs = roomList.map(r => r.slug);
            const i = slugs.indexOf(slug), j = act === 'room-up' ? i - 1 : i + 1;
            if (i < 0 || j < 0 || j >= slugs.length) return;
            [slugs[i], slugs[j]] = [slugs[j], slugs[i]];
            await api('PUT', '/admin/rooms/order', { slugs });
        } else if (act === 'room-del') {
            if (!confirm('Видалити кімнату? Її повідомлення перейдуть у першу кімнату списку.')) return;
            await api('DELETE', `/admin/rooms/${encodeURIComponent(slug)}`);
            showToast('Кімнату видалено');
        }
        loadRooms();
    }

    // ---------- Журнал ----------
    async function loadAudit() {
        loading();
        try {
            const rows = await api('GET', '/admin/audit?limit=100');
            panel().innerHTML = rows.length ? rows.map(r => `
                <div class="adm-card" style="font-size:13px;">
                    <b>${escapeHtml(r.actor)}</b> · ${escapeHtml(ACTION_LABEL[r.action] || r.action)} · ${escapeHtml(r.target_type)} #${r.target_id}
                    <span class="adm-muted"> · ${fmt(r.timestamp)}</span>
                    ${r.detail ? `<div class="adm-muted" style="margin-top:2px; word-break:break-word;">${escapeHtml(r.detail)}</div>` : ''}
                </div>`).join('') : '<div class="adm-muted">Журнал порожній</div>';
        } catch (e) { failed(e); }
    }

    // ---------- Дії ----------
    async function onPanelClick(e) {
        const b = e.target.closest('button[data-act]');
        if (!b) return;
        const act = b.dataset.act, id = parseInt(b.dataset.id, 10);
        if (act.startsWith('rp-')) {
            try { await onReportAction(act, b); } catch (err) { showToast(err.message, 'error'); }
            return;
        }
        if (act.startsWith('room-')) {
            try { await onRoomAction(act, b.dataset.slug, b); } catch (err) { showToast(err.message, 'error'); }
            return;
        }
        try {
            if (act === 'ban') {
                const reason = prompt('Причина блокування (необов\'язково):', '');
                if (reason === null) return;
                await api('POST', `/admin/users/${id}/ban`, { reason });
                showToast('Користувача заблоковано');
                loadUsers(document.getElementById('admUserSearch').value);
            } else if (act === 'unban') {
                await api('POST', `/admin/users/${id}/unban`);
                showToast('Користувача розблоковано');
                loadUsers(document.getElementById('admUserSearch').value);
            } else if (act === 'delete') {
                if (!confirm('Видалити безповоротно? Дію буде записано в журнал.')) return;
                await api('DELETE', `/admin/content/${b.dataset.kind}/${id}`);
                showToast('Видалено');
                b.closest('.adm-card').remove();
            }
        } catch (err) { showToast(err.message, 'error'); }
    }

    async function onPanelChange(e) {
        const t = e.target;
        if (t.id === 'admKind') return loadContent(t.value);
        if (t.dataset && t.dataset.act === 'role') {
            try {
                await api('POST', `/admin/users/${t.dataset.id}/role`, { role: t.value });
                showToast('Роль змінено');
            } catch (err) {
                showToast(err.message, 'error');
                loadUsers(document.getElementById('admUserSearch').value);
            }
        }
    }

    function onPanelInput(e) {
        if (e.target.id !== 'admUserSearch') return;
        clearTimeout(userSearchTimer);
        userSearchTimer = setTimeout(() => loadUsers(e.target.value.trim()), 300);
    }

    document.addEventListener('autospilnota:auth', init);
    document.addEventListener('DOMContentLoaded', init);
})();
