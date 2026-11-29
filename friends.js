// Сторінка «Друзі»: секретний код, запити, список друзів. Додати друга можна лише за його кодом.
// Бекенд: GET /friends, GET /friends/code, POST /friends/request, POST /friends/{id}/accept, DELETE /friends/{імʼя},
//         POST /friends/code/regenerate. Особисті повідомлення відкриваються в чаті (window.autospilnotaChat.openDm).

let frData = { friends: [], incoming: [], outgoing: [] };
let frCode = '';
let frCodeShown = false;
let frLoading = false;

function frCopy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise((resolve, reject) => {   // запасний шлях для http не на localhost
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.cssText = 'position:fixed; opacity:0;';
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand('copy') ? resolve() : reject(new Error('copy failed')); } catch (e) { reject(e); }
        ta.remove();
    });
}

function frRow(name, sub, buttons) {
    return `
        <div class="fr-row">
            <div class="fr-av">${escapeHtml(getInitials(name))}</div>
            <a class="fr-name" href="profile.html?user=${encodeURIComponent(name)}">${escapeHtml(name)}${sub ? `<span class="fr-sub">${escapeHtml(sub)}</span>` : ''}</a>
            ${buttons}
        </div>`;
}

function renderFriends() {
    const body = document.getElementById('frBody');
    const shown = frCodeShown ? frCode : 'AS-••••-••••';
    const inc = frData.incoming, out = frData.outgoing, fr = frData.friends;

    body.innerHTML = `
        <section class="fr-card" aria-labelledby="frCodeTitle">
            <h2 id="frCodeTitle"><i class="ti ti-key"></i> Ваш код друга</h2>
            <p class="fr-hint">Це секретний код: його бачите лише ви. Передайте його тому, кого хочете бачити в друзях, і він надішле вам запит.
                Якщо код потрапив не туди, замініть його, старий одразу перестане працювати.</p>
            <div class="fr-code-row">
                <span class="fr-code" id="frCodeText" aria-live="polite">${escapeHtml(shown)}</span>
                <button type="button" class="fr-btn" data-action="toggle-code">${frCodeShown ? 'Сховати' : 'Показати'}</button>
                <button type="button" class="fr-btn" data-action="copy-code">Копіювати</button>
                <button type="button" class="fr-btn danger" data-action="new-code">Новий код</button>
            </div>
        </section>

        <section class="fr-card" aria-labelledby="frAddTitle">
            <h2 id="frAddTitle"><i class="ti ti-user-plus"></i> Додати друга</h2>
            <p class="fr-hint">Введіть код, який вам надіслав друг (великі й малі літери, дефіси та пробіли не важливі).</p>
            <div class="fr-add">
                <input type="text" id="frCodeInput" placeholder="AS-XXXX-XXXX" maxlength="20" autocomplete="off" autocapitalize="characters" spellcheck="false">
                <button type="button" class="fr-btn primary" data-action="send-request">Надіслати запит</button>
            </div>
        </section>

        ${inc.length ? `
        <section class="fr-card">
            <h2><i class="ti ti-user-question"></i> Запити до вас <span class="fr-badge">${inc.length}</span></h2>
            <div class="fr-list">${inc.map(r => frRow(r.name, `${timeAgo(r.created_at)}`,
                `<button type="button" class="fr-btn primary" data-action="accept" data-id="${r.id}">Прийняти</button>
                 <button type="button" class="fr-btn" data-action="remove" data-name="${escapeHtml(r.name)}">Відхилити</button>`)).join('')}</div>
        </section>` : ''}

        ${out.length ? `
        <section class="fr-card">
            <h2><i class="ti ti-send"></i> Ваші запити</h2>
            <div class="fr-list">${out.map(r => frRow(r.name, `очікує відповіді · ${timeAgo(r.created_at)}`,
                `<button type="button" class="fr-btn" data-action="remove" data-name="${escapeHtml(r.name)}">Скасувати</button>`)).join('')}</div>
        </section>` : ''}

        <section class="fr-card">
            <h2><i class="ti ti-users"></i> Друзі ${fr.length ? `<span class="fr-sub" style="font-weight:400;">${fr.length}</span>` : ''}</h2>
            ${fr.length ? `<div class="fr-list">${fr.map(f => frRow(f.name, f.since ? `друзі з ${new Date(f.since).toLocaleDateString('uk-UA')}` : '',
                `<button type="button" class="fr-btn primary" data-action="message" data-name="${escapeHtml(f.name)}"><i class="ti ti-message"></i> Написати</button>
                 <button type="button" class="fr-btn danger" data-action="remove-friend" data-name="${escapeHtml(f.name)}" aria-label="Видалити з друзів">Видалити</button>`)).join('')}</div>`
              : '<div class="fr-empty">Друзів поки немає. Обміняйтеся кодами, щоб додати перших.</div>'}
        </section>`;
}

function renderFriendsLoggedOut() {
    document.getElementById('frBody').innerHTML = `
        <div class="fr-card" style="text-align:center; padding:40px 16px;">
            <i class="ti ti-lock" style="font-size:36px; color:var(--red); display:block; margin-bottom:8px;"></i>
            Увійдіть, щоб бачити друзів і свій код.<br>
            <button type="button" class="btn-red" id="frLoginBtn" style="margin-top:14px;">Увійти</button>
        </div>`;
}

async function loadFriends(silent) {
    if (frLoading) return;
    if (!appState.isLoggedIn) { renderFriendsLoggedOut(); return; }
    frLoading = true;
    try {
        const [data, code] = await Promise.all([api('GET', '/friends'), api('GET', '/friends/code')]);
        // не перемальовуємо, поки користувач щось вводить, щоб не збити введений код
        const typing = document.activeElement && document.activeElement.id === 'frCodeInput' && document.activeElement.value;
        frData = data;
        frCode = code.code;
        if (!(silent && typing)) renderFriends();
        if (typeof refreshFriendBadge === 'function') refreshFriendBadge();
    } catch (e) {
        if (!silent) {
            document.getElementById('frBody').innerHTML = `<div class="fr-card fr-empty">${escapeHtml(e.message || 'Не вдалося завантажити')}
                <br><button type="button" class="fr-btn" id="frRetry" style="margin-top:10px;">Спробувати ще раз</button></div>`;
        }
    } finally {
        frLoading = false;
    }
}

async function frAction(btn) {
    const act = btn.dataset.action, name = btn.dataset.name;
    try {
        if (act === 'toggle-code') { frCodeShown = !frCodeShown; renderFriends(); return; }
        if (act === 'copy-code') {
            await frCopy(frCode);
            showToast('Код скопійовано');
            return;
        }
        if (act === 'new-code') {
            if (!confirm('Замінити код? Старий код одразу перестане працювати.')) return;
            const r = await api('POST', '/friends/code/regenerate');
            frCode = r.code;
            frCodeShown = true;
            renderFriends();
            showToast('Новий код створено');
            return;
        }
        if (act === 'send-request') {
            const input = document.getElementById('frCodeInput');
            const code = input.value.trim();
            if (!code) { input.focus(); return; }
            const r = await api('POST', '/friends/request', { code });
            showToast(r.status === 'accepted' ? `Тепер ви друзі: ${r.name}` : `Запит надіслано: ${r.name}`);
            await loadFriends();
            return;
        }
        if (act === 'accept') {
            const r = await api('POST', `/friends/${btn.dataset.id}/accept`);
            showToast(`Тепер ви друзі: ${r.name}`);
            await loadFriends();
            return;
        }
        if (act === 'remove') {            // відхилити чужий запит або скасувати свій
            await api('DELETE', `/friends/${encodeURIComponent(name)}`);
            await loadFriends();
            return;
        }
        if (act === 'remove-friend') {
            if (!confirm(`Видалити ${name} з друзів? Листування зникне зі списку розмов.`)) return;
            await api('DELETE', `/friends/${encodeURIComponent(name)}`);
            showToast('Видалено з друзів');
            await loadFriends();
            return;
        }
        if (act === 'message') {
            if (window.autospilnotaChat) window.autospilnotaChat.openDm(name);
            else showToast('Чат ще завантажується, спробуйте за мить', 'error');
        }
    } catch (e) {
        showToast(e.message || 'Не вдалося виконати дію', 'error');
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const body = document.getElementById('frBody');
    body.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-action]');
        if (btn) { frAction(btn); return; }
        if (e.target.closest('#frLoginBtn')) openAuthModal();
        if (e.target.closest('#frRetry')) loadFriends();
    });
    body.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && e.target.id === 'frCodeInput') {
            e.preventDefault();
            frAction(body.querySelector('[data-action="send-request"]'));
        }
    });
    document.addEventListener('autospilnota:auth', () => loadFriends());
    // нові запити з'являються без перезавантаження сторінки
    setInterval(() => { if (!document.hidden && appState.isLoggedIn) loadFriends(true); }, 20000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) loadFriends(true); });
    if (appState.isLoggedIn) loadFriends(); else renderFriendsLoggedOut();
});
