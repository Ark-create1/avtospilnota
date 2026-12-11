// car.js — сторінка одного авто: банер, статистика, бортжурнал із голосуванням.
// Дані з бекенду: GET /cars/{id}, POST /cars/{id}/entries, POST /cars/{id}/entries/{entry}/vote

let currentCarId = null;
let currentCar = null;

const PLACEHOLDER_HUES = [215, 355, 160, 265, 195, 25];
function brandHue(str) {
    let h = 0;
    for (const ch of String(str)) h = (h * 31 + ch.charCodeAt(0)) % 997;
    return PLACEHOLDER_HUES[h % PLACEHOLDER_HUES.length];
}

function isSafeImageUrl(url) {
    return typeof url === 'string' && /^(https?:\/\/|data:image\/)/i.test(url);
}

document.addEventListener('DOMContentLoaded', () => {
    const params = new URLSearchParams(window.location.search);
    const id = params.get('id');
    if (!id || !/^\d+$/.test(id)) {
        document.getElementById('carTitle').textContent = 'Авто не знайдено';
        return;
    }
    currentCarId = id;
    loadCar();

    // Після входу чи виходу змінюються «мої» голоси й право додавати записи
    document.addEventListener('autospilnota:auth', () => loadCar());

    // Голосування за записи та повторна спроба: оновлюємо лише пілюлю й статистику, стрічка не стрибає
    const entriesListEl = document.getElementById('entriesList');
    if (entriesListEl) {
        entriesListEl.addEventListener('click', (e) => {
            if (e.target.closest('[data-action="retry"]')) {
                loadCar();
                return;
            }
            const btn = e.target.closest('.vote-btn');
            if (btn) { handleVote(btn); return; }
            const card = e.target.closest('.entry-card.blog');
            if (card && !e.target.closest('a, button, .vote-pill')) window.location.href = `entry.html?id=${card.dataset.entryId}`;
        });
    }

    // Обкладинка запису: фото з пристрою (стискається) або посилання
    let pendingCover = '';
    const coverFile = document.getElementById('entryCoverFile');
    const coverUrl = document.getElementById('entryCover');
    const coverPreview = document.getElementById('entryCoverPreview');

    function showCoverPreview() {
        if (!coverPreview) return;
        coverPreview.innerHTML = pendingCover
            ? `<div class="cover-preview"><img src="${escapeHtml(pendingCover)}" alt=""><button type="button" class="cover-preview-clear" id="entryCoverClear" aria-label="Прибрати фото">&times;</button></div>`
            : '';
        const clearBtn = document.getElementById('entryCoverClear');
        if (clearBtn) {
            clearBtn.addEventListener('click', () => {
                pendingCover = '';
                coverFile.value = '';
                showCoverPreview();
            });
        }
    }

    if (coverFile) {
        coverFile.addEventListener('change', async () => {
            const file = coverFile.files[0];
            if (!file) return;
            if (!file.type.startsWith('image/')) {
                coverFile.value = '';
                return showToast('Оберіть файл-зображення', 'error');
            }
            coverUrl.value = '';
            coverPreview.innerHTML = '<div style="font-size:12px; color:var(--text-hint);">Обробка фото...</div>';
            try {
                pendingCover = await resizeImageFile(file, 900, 0.6);
                showCoverPreview();
            } catch (err) {
                showToast('Не вдалось обробити фото, спробуйте інше', 'error');
                pendingCover = '';
                coverFile.value = '';
                showCoverPreview();
            }
        });
    }

    // Якщо ввели посилання — прибираємо вибране з пристрою
    if (coverUrl) {
        coverUrl.addEventListener('input', () => {
            if (coverUrl.value.trim() && pendingCover) {
                pendingCover = '';
                coverFile.value = '';
                showCoverPreview();
            }
        });
    }

    // Форма нового запису відкривається вікном по центру
    const setEntryForm = (open) => document.body.classList.toggle('entry-form-open', !!open);
    const openBtn = document.getElementById('openEntryForm');
    if (openBtn) openBtn.addEventListener('click', () => setEntryForm(true));
    const closeBtn = document.getElementById('closeEntryForm');
    if (closeBtn) closeBtn.addEventListener('click', () => setEntryForm(false));
    const overlay = document.getElementById('entryOverlay');
    if (overlay) overlay.addEventListener('click', () => setEntryForm(false));
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setEntryForm(false); });

    const entrySubmit = document.getElementById('entrySubmit');
    if (entrySubmit) {
        entrySubmit.addEventListener('click', async () => {
            if (!appState.isLoggedIn) {
                showToast('Увійдіть, щоб додати запис', 'error');
                openAuthModal();
                return;
            }

            const title = document.getElementById('entryTitle').value.trim();
            const text = document.getElementById('entryText').value.trim();
            const tagsRaw = document.getElementById('entryTags').value.trim();
            const type = document.getElementById('entryType').value;
            const urlCover = document.getElementById('entryCover').value.trim();
            if (urlCover && !/^https?:\/\//i.test(urlCover)) {
                return showToast('Посилання на фото має починатися з http:// або https://', 'error');
            }
            const cover = pendingCover || urlCover;

            if (!title) return showToast('Напишіть заголовок запису', 'error');

            const tags = tagsRaw
                ? tagsRaw.split(',').map(t => t.trim().toLowerCase()).filter(Boolean)
                : [];

            // витрати (необов'язково)
            const costRaw = document.getElementById('entryCost').value.trim();
            const body = { type, title, text, cover, tags };
            if (costRaw !== '') {
                const cost = Number(costRaw.replace(',', '.'));
                if (!isFinite(cost) || cost < 0) return showToast('Сума має бути числом від 0', 'error');
                body.cost = cost;
                body.currency = document.getElementById('entryCurrency').value;
            }
            body.category = document.getElementById('entryCategory').value;
            const mil = document.getElementById('entryMileage').value.trim();
            if (mil !== '') body.mileage = parseInt(mil, 10);
            const dateVal = document.getElementById('entryDate').value;
            if (dateVal) body.spent_at = new Date(dateVal + 'T12:00:00').getTime();

            entrySubmit.disabled = true;
            try {
                await api('POST', `/cars/${currentCarId}/entries`, body);
                ['entryCost', 'entryMileage', 'entryDate'].forEach(id => { document.getElementById(id).value = ''; });
                document.getElementById('entryCategory').value = '';
                document.getElementById('entryTitle').value = '';
                document.getElementById('entryText').value = '';
                document.getElementById('entryTags').value = '';
                document.getElementById('entryCover').value = '';
                pendingCover = '';
                document.getElementById('entryCoverFile').value = '';
                showCoverPreview();
                showToast('Запис додано');
                setEntryForm(false);
                await loadCar();
            } catch (e) {
                showToast(e.message, 'error');
            } finally {
                entrySubmit.disabled = false;
            }
        });
    }
});

// ====================== ЗАВАНТАЖЕННЯ ======================
async function loadCar() {
    try {
        currentCar = await api('GET', `/cars/${currentCarId}`);
    } catch (e) {
        if (e.status === 404) {
            document.getElementById('carTitle').textContent = 'Авто не знайдено';
            return;
        }
        if (!currentCar) {
            document.getElementById('entriesList').innerHTML =
                `<div class="entries-empty">${escapeHtml(e.message)}
                    <div style="margin-top:12px;"><button class="btn-red" data-action="retry"><i class="ti ti-refresh"></i> Спробувати ще</button></div>
                </div>`;
        }
        return;
    }
    renderCarHeader(currentCar);
    renderEntries(currentCar.entries || []);
    updateOwnerBox();
}

// Форма нового запису — лише для власника авто
function updateOwnerBox() {
    const openBtn = document.getElementById('openEntryForm');
    if (!openBtn || !currentCar) return;
    const isOwner = appState.isLoggedIn && appState.currentUser === currentCar.owner;
    openBtn.style.display = isOwner ? 'inline-flex' : 'none';
    if (!isOwner) document.body.classList.remove('entry-form-open');
}

// Один користувач — один голос. Якщо голос уже є, будь-який клік лише знімає його.
async function handleVote(btn) {
    if (btn.dataset.busy) return;
    if (!appState.isLoggedIn) {
        showToast('Щоб голосувати, потрібно увійти', 'error');
        openAuthModal();
        return;
    }
    const entryId = parseInt(btn.dataset.entryId, 10);
    const dir = parseInt(btn.dataset.vote, 10);
    const entry = (currentCar.entries || []).find(e => e.id === entryId);
    if (!entry) return;

    const next = (entry.my_vote || 0) !== 0 ? 0 : dir;
    btn.dataset.busy = '1';
    try {
        const res = await api('POST', `/cars/${currentCarId}/entries/${entryId}/vote`, { vote: next });
        entry.score = res.score;
        entry.my_vote = res.my_vote;
        refreshEntryVote(entryId);
        renderCarStats(currentCar);
    } catch (e) {
        showToast(e.message, 'error');
        delete btn.dataset.busy;
    }
}

// ====================== ВІДОБРАЖЕННЯ ======================
function renderCarHeader(car) {
    const hero = document.getElementById('carHero');
    if (hero) hero.style.setProperty('--h', brandHue(car.make));

    // Фон банера: найновіше фото з бортжурналу або градієнт за маркою
    const bg = document.getElementById('carHeroBg');
    if (bg) {
        const withCover = (car.entries || []).find(e => isSafeImageUrl(e.cover));
        const heroSrc = isSafeImageUrl(car.photo) ? car.photo : (withCover ? withCover.cover : '');
        bg.innerHTML = heroSrc
            ? `<img src="${escapeHtml(heroSrc)}" alt="" onerror="this.remove()">`
            : '';
    }

    document.getElementById('carTitle').textContent = `${car.make} ${car.model}`;
    document.title = `${car.make} ${car.model} — АвтоСпільнота`;

    const chips = [];
    if (car.year) chips.push(`<span class="hero-chip">${escapeHtml(String(car.year))}</span>`);
    if (car.engine_code) chips.push(`<span class="hero-chip mono">${escapeHtml(car.engine_code)}</span>`);
    if (car.mileage) chips.push(`<span class="hero-chip">${escapeHtml(car.mileage.toLocaleString('uk-UA'))} км</span>`);
    document.getElementById('carChips').innerHTML = chips.join('') + bmBtn('car', car.id, { label: true });

    document.getElementById('carMeta').innerHTML =
        `Власник: <a href="profile.html?user=${encodeURIComponent(car.owner)}">${escapeHtml(car.owner)}</a>` +
        (car.created_at ? ` · додано ${timeAgo(car.created_at)}` : '');

    // перемикач приватності бачить лише власник
    if (appState.isLoggedIn && appState.currentUser === car.owner) {
        document.getElementById('carMeta').insertAdjacentHTML('beforeend',
            ` · <button type="button" id="carPrivBtn" style="border:1px solid var(--border); background:var(--bg-card); color:var(--text); border-radius:8px; padding:2px 10px; font:inherit; font-size:12px; cursor:pointer;">` +
            `${car.is_private ? '🔒 Приватне: показати всім' : '🌐 Публічне: зробити приватним'}</button>`);
        document.getElementById('carPrivBtn').addEventListener('click', async (e) => {
            const pbtn = e.currentTarget;
            pbtn.disabled = true;
            try {
                const upd = await api('PATCH', `/cars/${car.id}`, { is_private: !car.is_private });
                car.is_private = upd.is_private;
                showToast(upd.is_private ? 'Авто тепер бачите лише ви' : 'Авто знову публічне');
                renderCarHeader(car);
            } catch (err) { showToast(err.message, 'error'); pbtn.disabled = false; }
        });
    }

    renderCarStats(car);
}

function renderCarStats(car) {
    const el = document.getElementById('carStats');
    if (!el || !car) return;
    const entries = car.entries || [];
    const total = entries.reduce((sum, e) => sum + (e.score || 0), 0);
    el.innerHTML =
        `<span class="stat-pill"><i class="ti ti-notes"></i> Записів <b>${entries.length}</b></span>` +
        `<span class="stat-pill"><i class="ti ti-star"></i> Рейтинг <b>${total > 0 ? '+' : ''}${total}</b></span>`;
}

function entryVoteHtml(carId, e) {
    const info = ENTRY_TYPES[getEntryType(e)];
    const mine = e.my_vote || 0;
    return voteButtonsHtml({
        score: e.score || 0,
        up: mine > 0,
        down: mine < 0,
        attrs: `data-car-id="${escapeHtml(String(carId))}" data-entry-id="${escapeHtml(String(e.id))}"`,
        upLabel: info.upLabel,
        cls: 'vote-pill-v'
    });
}

// Оновлюємо лише пілюлю одного запису
function refreshEntryVote(entryId) {
    if (!currentCar) return;
    const entry = (currentCar.entries || []).find(e => e.id === entryId);
    if (!entry) return;
    document.querySelectorAll('#entriesList .entry-card').forEach(card => {
        if (card.dataset.entryId !== String(entryId)) return;
        const old = card.querySelector('.vote-pill');
        if (old) old.outerHTML = entryVoteHtml(currentCar.id, entry);
    });
}

function renderEntries(entries) {
    const list = document.getElementById('entriesList');
    const countEl = document.getElementById('entriesCount');
    if (!list || !countEl) return;

    countEl.textContent = entries.length;

    if (entries.length === 0) {
        list.innerHTML = `<div class="entries-empty">Записів у бортжурналі поки немає.</div>`;
        return;
    }

    list.innerHTML = entries.map(e => {
        const type = getEntryType(e);
        const info = ENTRY_TYPES[type];
        const href = `entry.html?id=${encodeURIComponent(String(e.id))}`;
        const carName = currentCar ? `${currentCar.make} ${currentCar.model}` : '';
        const hue = brandHue(carName);
        const cover = isSafeImageUrl(e.cover)
            ? `<a class="blog-cover" href="${href}"><img src="${escapeHtml(e.cover)}" alt="" loading="lazy" onerror="this.closest('.blog-cover').remove()"></a>`
            : `<a class="blog-cover" href="${href}"><div class="blog-ph" style="background:linear-gradient(135deg,hsl(${hue},55%,38%),hsl(${(hue + 40) % 360},60%,26%));"><i class="ti ${info.icon}"></i></div></a>`;
        const plain = String(e.text || '').replace(/\s+/g, ' ').trim();
        const excerpt = plain.length > 220 ? plain.slice(0, 220).replace(/\s+\S*$/, '') + '…' : plain;
        return `
            <article class="entry-card blog" data-entry-id="${escapeHtml(String(e.id))}">
                ${cover}
                <div class="blog-body">
                    <div class="entry-head">
                        <span class="type-badge type-${type}"><i class="ti ${info.icon}"></i> ${info.label}</span>
                        <span class="entry-time">${timeAgo(e.timestamp)}</span>
                        ${e.cost !== null && e.cost !== undefined ? `<span class="entry-time" style="font-weight:600;color:var(--text);"><i class="ti ti-cash"></i> ${formatMoney(e.cost, e.currency)}</span>` : ''}
                        ${bmBtn('entry', e.id)}
                    </div>
                    <h3 class="entry-title"><a href="${href}">${escapeHtml(e.title)}</a></h3>
                    ${excerpt ? `<div class="blog-excerpt">${escapeHtml(excerpt)}</div>` : ''}
                    ${(e.tags || []).length ? `<div class="entry-tags">${e.tags.map(t => `<span class="tag">${escapeHtml(t)}</span>`).join('')}</div>` : ''}
                    <div class="blog-foot">
                        ${entryVoteHtml(currentCar.id, e)}
                        <a class="blog-more" href="${href}">Читати далі →</a>
                    </div>
                </div>
            </article>
        `;
    }).join('');
}
