// sto.js — відгуки на СТО, лайки, відповіді власника та розширена сторінка партнерського СТО.
// API: GET /masters/{id}/reviews, PUT/DELETE /masters/{id}/review, PUT/DELETE /masters/reviews/{id}/like,
//      POST/DELETE /masters/reviews/{id}/reply, PUT /masters/{id}/details, PATCH /admin/masters/{id}

(function () {
    const SORTS = [['top', 'Корисні'], ['new', 'Нові'], ['high', 'Спершу високі'], ['low', 'Спершу низькі']];

    function css() {
        if (document.getElementById('stoCss')) return;
        const s = document.createElement('style');
        s.id = 'stoCss';
        s.textContent = `
            .stars { display: inline-block; letter-spacing: 1px; line-height: 1; font-size: 15px; background: linear-gradient(90deg, #f5a524 var(--p, 0%), var(--border-strong) var(--p, 0%)); -webkit-background-clip: text; background-clip: text; color: transparent; -webkit-text-fill-color: transparent; }
            .mp-rating { display: flex; align-items: center; gap: 6px; margin: 2px 0 8px; font-size: 13px; cursor: pointer; color: var(--text-muted); }
            .mp-rating b { color: var(--text); }
            .partner-badge { display: inline-flex; align-items: center; gap: 4px; background: linear-gradient(135deg, #ffe08a, #e0a526); color: #3b2600; font-size: 11px; font-weight: 700; padding: 2px 9px; border-radius: 20px; margin-left: 6px; vertical-align: middle; }
            .sto-ov { position: fixed; inset: 0; z-index: 3050; background: rgba(0,0,0,.55); display: flex; align-items: flex-end; justify-content: center; }
            .sto-sheet { background: var(--bg-card); color: var(--text); width: min(640px, 100%); max-height: 92vh; overflow-y: auto; border-radius: 18px 18px 0 0; padding: 18px 18px 26px; box-shadow: 0 -10px 40px rgba(0,0,0,.35); }
            .sto-sheet.big { width: min(940px, 100%); }
            @media (min-width: 700px) { .sto-ov { align-items: center; padding: 20px; } .sto-sheet { border-radius: 18px; max-height: 90vh; } }
            .sto-head { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 12px; }
            .sto-head h3 { margin: 0; font-size: 18px; line-height: 1.3; flex: 1; word-break: break-word; }
            .sto-x { border: none; background: none; color: var(--text-hint); font-size: 26px; line-height: 1; cursor: pointer; min-width: 36px; min-height: 36px; }
            .rv-summary { display: grid; grid-template-columns: 110px 1fr; gap: 16px; align-items: center; margin-bottom: 14px; }
            .rv-avg { text-align: center; } .rv-avg b { display: block; font-size: 34px; font-family: 'Unbounded', sans-serif; line-height: 1.1; }
            .rv-dist { display: grid; gap: 4px; font-size: 12px; color: var(--text-muted); }
            .rv-dist div { display: grid; grid-template-columns: 14px 1fr 24px; gap: 6px; align-items: center; }
            .rv-dist i { display: block; height: 7px; border-radius: 4px; background: #f5a524; }
            .rv-dist span.bar { height: 7px; border-radius: 4px; background: var(--border); overflow: hidden; }
            .rv-form { border: 1px solid var(--border); background: var(--bg); border-radius: 12px; padding: 12px; margin-bottom: 14px; }
            .rv-pick { display: flex; gap: 4px; margin-bottom: 8px; }
            .rv-pick button { border: none; background: none; font-size: 30px; line-height: 1; cursor: pointer; color: var(--border-strong); padding: 2px; }
            .rv-pick button.on { color: #f5a524; }
            .rv-form textarea, .sto-in { width: 100%; box-sizing: border-box; border: 1px solid var(--border-strong); background: var(--bg-card); color: var(--text); border-radius: 10px; padding: 10px 12px; font: inherit; font-size: 14px; }
            .rv-form textarea { min-height: 80px; resize: vertical; margin-bottom: 8px; }
            .rv-bar { display: flex; align-items: center; gap: 8px; margin: 6px 0 10px; font-size: 13px; }
            .rv-bar select { padding: 6px 10px; border-radius: 8px; border: 1px solid var(--border-strong); background: var(--bg-card); color: var(--text); font: inherit; }
            .rv-item { padding: 12px 0; border-top: 1px solid var(--border); }
            .rv-top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
            .rv-top a { font-weight: 700; color: inherit; text-decoration: none; }
            .rv-top .t { color: var(--text-hint); font-size: 12px; }
            .rv-text { font-size: 14.5px; line-height: 1.6; margin: 6px 0 8px; white-space: pre-line; word-break: break-word; }
            .rv-act { display: flex; align-items: center; gap: 4px; }
            .rv-like { display: inline-flex; align-items: center; gap: 5px; border: 1px solid var(--border-strong); background: var(--bg-card); color: var(--text-muted); border-radius: 20px; padding: 4px 11px; cursor: pointer; font: inherit; font-size: 12.5px; }
            .rv-like.on { color: var(--red); border-color: var(--red); background: var(--red-light); }
            .rv-reply { margin: 8px 0 0 12px; padding: 8px 12px; border-left: 3px solid #e0a526; background: var(--bg); border-radius: 0 10px 10px 0; font-size: 13.5px; }
            .rv-reply small { display: block; color: var(--text-hint); margin-bottom: 2px; }
            .sto-btn { padding: 9px 16px; border-radius: 10px; border: 1px solid var(--border-strong); background: var(--bg-card); color: var(--text); cursor: pointer; font: inherit; font-size: 13.5px; text-decoration: none; display: inline-flex; align-items: center; gap: 6px; }
            .sto-btn.primary { background: var(--red); border-color: var(--red); color: #fff; font-weight: 600; }
            .sto-btn.sm { padding: 5px 11px; font-size: 12.5px; }
            .sto-btn:disabled { opacity: .6; cursor: default; }
            .sto-err { color: var(--red); font-size: 13px; margin: 6px 0; }
            .pw-grid { display: grid; grid-template-columns: 1.2fr 1fr; gap: 18px; }
            @media (max-width: 760px) { .pw-grid { grid-template-columns: 1fr; } .rv-summary { grid-template-columns: 1fr; } }
            .pw-box { border: 1px solid var(--border); border-radius: 12px; padding: 14px; margin-bottom: 14px; background: var(--bg); }
            .pw-box h4 { margin: 0 0 10px; font-size: 13px; color: var(--text-muted); font-weight: 600; text-transform: uppercase; letter-spacing: .04em; }
            .pw-svc { display: flex; justify-content: space-between; gap: 12px; padding: 7px 0; border-bottom: 1px solid var(--border); font-size: 14px; }
            .pw-svc:last-child { border-bottom: none; } .pw-svc b { white-space: nowrap; }
            .pw-contact { display: flex; align-items: center; gap: 8px; padding: 6px 0; font-size: 14px; word-break: break-word; }
            .pw-contact a { color: inherit; } .pw-contact i { color: var(--red); font-size: 18px; }
            .pw-actions { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0 14px; }
            .pw-edit label { display: block; font-size: 12.5px; color: var(--text-muted); margin: 10px 0 4px; }
            .pw-svc-row { display: grid; grid-template-columns: 1fr 120px 34px; gap: 6px; margin-bottom: 6px; }
        `;
        document.head.appendChild(s);
    }

    // українські числівники: 1 відгук, 2-4 відгуки, 5+ відгуків
    function plUk(n, forms) {
        const a = Math.abs(n) % 100, b = a % 10;
        if (a > 10 && a < 20) return forms[2];
        if (b === 1) return forms[0];
        if (b >= 2 && b <= 4) return forms[1];
        return forms[2];
    }
    window.plReviews = (n) => `${n} ${plUk(n, ['відгук', 'відгуки', 'відгуків'])}`;

    function starsHtml(avg) {
        const pct = avg ? Math.max(0, Math.min(100, avg / 5 * 100)) : 0;
        return `<span class="stars" style="--p:${pct.toFixed(0)}%" aria-label="Оцінка ${avg || 0} з 5">★★★★★</span>`;
    }
    window.stoStarsHtml = starsHtml;

    function sheet(big) {
        css();
        const ov = document.createElement('div');
        ov.className = 'sto-ov';
        ov.innerHTML = `<div class="sto-sheet${big ? ' big' : ''}" role="dialog" aria-modal="true"></div>`;
        const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
        const onKey = (e) => { if (e.key === 'Escape') close(); };
        document.addEventListener('keydown', onKey);
        ov.addEventListener('mousedown', (e) => { if (e.target === ov) close(); });
        document.body.appendChild(ov);
        return { el: ov.firstElementChild, close };
    }

    function syncMaster(m, page) {          // оновлюємо рейтинг у картці, списку й на карті без перезавантаження
        m.rating_avg = page.rating_avg; m.rating_count = page.rating_count;
        if (typeof cardMasterId !== 'undefined' && cardMasterId === m.id && document.getElementById('masterCard').classList.contains('show')) showMasterCard(m);
        if (typeof renderMastersList === 'function') renderMastersList();
    }

    // ---------------- відгуки ----------------
    async function mountReviews(box, m, state) {
        state = state || { sort: 'top' };
        box.innerHTML = '<div style="padding:16px;color:var(--text-hint);">Завантаження відгуків...</div>';
        let page;
        try { page = await api('GET', `/masters/${m.id}/reviews?sort=${state.sort}`); }
        catch (e) { box.innerHTML = `<div class="sto-err">${escapeHtml(e.message || 'Не вдалося завантажити відгуки')}</div>`; return; }
        syncMaster(m, page);
        const canReply = m.is_owner || (typeof isStaff === 'function' && isStaff());
        const total = page.rating_count || 0;
        const draw = () => {
            const my = page.my_review;
            box.innerHTML = `
                <div class="rv-summary">
                    <div class="rv-avg"><b>${total ? page.rating_avg.toFixed(1) : '—'}</b>${starsHtml(page.rating_avg)}<div style="font-size:12px;color:var(--text-hint);margin-top:4px;">${total ? plReviews(total) : 'Ще немає відгуків'}</div></div>
                    <div class="rv-dist">${[5, 4, 3, 2, 1].map(n => `<div><span>${n}</span><span class="bar"><i style="width:${total ? (page.distribution[n] / total * 100).toFixed(0) : 0}%"></i></span><span>${page.distribution[n]}</span></div>`).join('')}</div>
                </div>
                ${page.can_review ? `<div class="rv-form">
                    <div style="font-weight:700;font-size:14px;margin-bottom:6px;">${my ? 'Ваш відгук' : 'Залишити відгук'}</div>
                    <div class="rv-pick" data-rating="${my ? my.rating : 0}">${[1, 2, 3, 4, 5].map(n => `<button type="button" data-n="${n}" class="${my && n <= my.rating ? 'on' : ''}" aria-label="${n} з 5">★</button>`).join('')}</div>
                    <textarea maxlength="1000" placeholder="Як вас обслужили? Що зробили, скільки коштувало, чи вклались у терміни (необов'язково)">${my ? escapeHtml(my.text) : ''}</textarea>
                    <div class="sto-err" hidden></div>
                    <div style="display:flex;gap:8px;"><button type="button" class="sto-btn primary" data-save>${my ? 'Зберегти' : 'Опублікувати'}</button>${my ? '<button type="button" class="sto-btn" data-del>Видалити</button>' : ''}</div>
                </div>` : `<div class="rv-form" style="font-size:13.5px;color:var(--text-muted);">${escapeHtml(page.cant_review_reason || '')}${!appState.isLoggedIn ? ' <button type="button" class="sto-btn sm primary" data-login style="margin-left:6px;">Увійти</button>' : ''}</div>`}
                <div class="rv-bar"><span>Сортувати:</span><select data-sort>${SORTS.map(([v, l]) => `<option value="${v}"${v === state.sort ? ' selected' : ''}>${l}</option>`).join('')}</select></div>
                ${page.reviews.length ? page.reviews.map(r => `
                    <div class="rv-item" data-id="${r.id}">
                        <div class="rv-top">${starsHtml(r.rating)}<a href="profile.html?user=${encodeURIComponent(r.author)}">${escapeHtml(r.author)}</a><span class="t">${timeAgo(r.updated_at)}</span></div>
                        ${r.text ? `<div class="rv-text">${escapeHtml(r.text)}</div>` : ''}
                        <div class="rv-act">
                            <button type="button" class="rv-like${r.liked_by_me ? ' on' : ''}" data-like="${r.id}" ${r.mine ? 'disabled title="За власний відгук лайк не ставиться"' : ''}><i class="ti ${r.liked_by_me ? 'ti-thumb-up-filled' : 'ti-thumb-up'}"></i> Корисно${r.likes ? ' · ' + r.likes : ''}</button>
                            ${reportBtn('review', r.id, r.author)}
                            ${canReply && !r.reply ? `<button type="button" class="sto-btn sm" data-reply="${r.id}"><i class="ti ti-send"></i> Відповісти</button>` : ''}
                        </div>
                        ${r.reply ? `<div class="rv-reply"><small>Відповідь закладу · ${timeAgo(r.reply_at)}${canReply ? ` · <a href="#" data-delreply="${r.id}">видалити</a>` : ''}</small>${escapeHtml(r.reply)}</div>` : ''}
                    </div>`).join('') : ''}`;
            wire();
        };
        const reload = () => mountReviews(box, m, state);
        const wire = () => {
            const pick = box.querySelector('.rv-pick');
            if (pick) pick.addEventListener('click', (e) => {
                const b = e.target.closest('button[data-n]'); if (!b) return;
                const n = +b.dataset.n; pick.dataset.rating = n;
                pick.querySelectorAll('button').forEach(x => x.classList.toggle('on', +x.dataset.n <= n));
            });
            const save = box.querySelector('[data-save]');
            if (save) save.addEventListener('click', async () => {
                const err = box.querySelector('.sto-err'), rating = +pick.dataset.rating;
                err.hidden = true;
                if (!rating) { err.textContent = 'Поставте оцінку від 1 до 5 зірок'; err.hidden = false; return; }
                save.disabled = true;
                try { await api('PUT', `/masters/${m.id}/review`, { rating, text: box.querySelector('textarea').value.trim() }); showToast('Відгук збережено'); reload(); }
                catch (e) { err.textContent = e.message || 'Не вдалося зберегти'; err.hidden = false; save.disabled = false; }
            });
            const del = box.querySelector('[data-del]');
            if (del) del.addEventListener('click', async () => {
                if (!confirm('Видалити ваш відгук?')) return;
                try { await api('DELETE', `/masters/${m.id}/review`); reload(); } catch (e) { showToast(e.message, 'error'); }
            });
            const login = box.querySelector('[data-login]');
            if (login) login.addEventListener('click', () => openAuthModal());
            box.querySelector('[data-sort]').addEventListener('change', (e) => { state.sort = e.target.value; reload(); });
            box.querySelectorAll('[data-like]').forEach(b => b.addEventListener('click', async () => {
                if (!appState.isLoggedIn) { showToast('Увійдіть, щоб ставити лайки', 'error'); openAuthModal(); return; }
                const on = b.classList.contains('on');
                try { await api(on ? 'DELETE' : 'PUT', `/masters/reviews/${b.dataset.like}/like`); reload(); } catch (e) { showToast(e.message, 'error'); }
            }));
            box.querySelectorAll('[data-reply]').forEach(b => b.addEventListener('click', () => {
                const text = prompt('Відповідь від імені закладу (до 800 символів):');
                if (!text || !text.trim()) return;
                api('POST', `/masters/reviews/${b.dataset.reply}/reply`, { text: text.trim() }).then(reload).catch(e => showToast(e.message, 'error'));
            }));
            box.querySelectorAll('[data-delreply]').forEach(a => a.addEventListener('click', (e) => {
                e.preventDefault();
                api('DELETE', `/masters/reviews/${a.dataset.delreply}/reply`).then(reload).catch(err => showToast(err.message, 'error'));
            }));
        };
        draw();
    }

    window.openStoReviews = function (m) {
        const sh = sheet(false);
        sh.el.innerHTML = `<div class="sto-head"><h3>${escapeHtml(m.name)}${m.tier === 'partner' ? '<span class="partner-badge"><i class="ti ti-award"></i> Партнер</span>' : ''}<div style="font-size:12.5px;color:var(--text-muted);font-weight:400;margin-top:2px;">Відгуки</div></h3><button type="button" class="sto-x" aria-label="Закрити">&times;</button></div><div id="stoRv"></div>`;
        sh.el.querySelector('.sto-x').addEventListener('click', sh.close);
        mountReviews(sh.el.querySelector('#stoRv'), m);
    };

    // ---------------- розширена сторінка партнера ----------------
    window.openPartnerWindow = function (m) {
        const sh = sheet(true);
        const canEdit = m.is_owner || (typeof isStaff === 'function' && isStaff());
        const d = m.details || {};
        const route = `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(m.lat + ',' + m.lng)}`;
        const tel = (p) => String(p).replace(/[^\d+]/g, '');
        const handle = (v) => String(v || '').replace(/^@/, '');
        const view = () => {
            const phones = [...new Set([m.phone, ...(d.phones || [])].filter(Boolean))];   // рахуємо щоразу: після збереження список змінюється
            sh.el.innerHTML = `
                <div class="sto-head"><h3>${escapeHtml(m.name)}<span class="partner-badge"><i class="ti ti-award"></i> Партнер</span>
                    <div style="font-size:13px;color:var(--text-muted);font-weight:400;margin-top:4px;"><i class="ti ti-map-pin"></i> ${escapeHtml(m.address)}</div>
                    <div class="mp-rating" style="margin-top:6px;cursor:default;">${starsHtml(m.rating_avg)} ${m.rating_count ? `<b>${m.rating_avg.toFixed(1)}</b> <span>(${m.rating_count})</span>` : '<span>Ще немає відгуків</span>'}</div></h3>
                    <button type="button" class="sto-x" aria-label="Закрити">&times;</button></div>
                <div class="pw-actions">
                    <a class="sto-btn primary" href="${route}" target="_blank" rel="noopener"><i class="ti ti-route"></i> Маршрут</a>
                    ${phones[0] ? `<a class="sto-btn" href="tel:${tel(phones[0])}"><i class="ti ti-phone"></i> Подзвонити</a>` : ''}
                    ${canEdit ? '<button type="button" class="sto-btn" data-edit><i class="ti ti-edit"></i> Редагувати сторінку</button>' : ''}
                </div>
                <div class="pw-grid">
                    <div>
                        ${d.about || m.description ? `<div class="pw-box"><h4>Про заклад</h4><div style="white-space:pre-line;line-height:1.65;font-size:14.5px;">${escapeHtml(d.about || m.description)}</div></div>` : ''}
                        ${(d.services || []).length ? `<div class="pw-box"><h4>Послуги та ціни</h4>${d.services.map(s => `<div class="pw-svc"><span>${escapeHtml(s.name)}</span><b>${escapeHtml(s.price || '')}</b></div>`).join('')}</div>` : ''}
                        ${(m.specialization || []).length ? `<div class="pw-box"><h4>Спеціалізація</h4><div style="display:flex;gap:6px;flex-wrap:wrap;">${m.specialization.map(s => `<span style="background:var(--red-light);color:var(--red);border-radius:20px;padding:3px 11px;font-size:12.5px;">${escapeHtml(s)}</span>`).join('')}</div></div>` : ''}
                    </div>
                    <div>
                        <div class="pw-box"><h4>Контакти</h4>
                            ${phones.map(p => `<div class="pw-contact"><i class="ti ti-phone"></i><a href="tel:${tel(p)}">${escapeHtml(p)}</a></div>`).join('')}
                            ${d.website ? `<div class="pw-contact"><i class="ti ti-world"></i><a href="${escapeHtml(d.website)}" target="_blank" rel="noopener nofollow">${escapeHtml(d.website.replace(/^https?:\/\//, ''))}</a></div>` : ''}
                            ${d.telegram ? `<div class="pw-contact"><i class="ti ti-brand-telegram"></i><a href="https://t.me/${encodeURIComponent(handle(d.telegram))}" target="_blank" rel="noopener">${escapeHtml(d.telegram)}</a></div>` : ''}
                            ${d.whatsapp ? `<div class="pw-contact"><i class="ti ti-brand-whatsapp"></i><a href="https://wa.me/${tel(d.whatsapp).replace('+', '')}" target="_blank" rel="noopener">${escapeHtml(d.whatsapp)}</a></div>` : ''}
                            ${d.viber ? `<div class="pw-contact"><i class="ti ti-phone-call"></i><a href="viber://chat?number=${encodeURIComponent(tel(d.viber))}">Viber ${escapeHtml(d.viber)}</a></div>` : ''}
                        </div>
                        ${d.hours ? `<div class="pw-box"><h4>Години роботи</h4><div style="white-space:pre-line;font-size:14px;line-height:1.6;"><i class="ti ti-clock" style="color:var(--red);"></i> ${escapeHtml(d.hours)}</div></div>` : ''}
                    </div>
                </div>
                <h4 style="margin:6px 0 8px;font-size:15px;">Відгуки</h4><div id="pwReviews"></div>`;
            sh.el.querySelector('.sto-x').addEventListener('click', sh.close);
            const eb = sh.el.querySelector('[data-edit]'); if (eb) eb.addEventListener('click', edit);
            mountReviews(sh.el.querySelector('#pwReviews'), m);
        };
        const edit = () => {
            const svc = (d.services || []).slice();
            const rows = () => svc.map((s, i) => `<div class="pw-svc-row"><input class="sto-in" data-sn="${i}" maxlength="80" placeholder="Послуга" value="${escapeHtml(s.name)}"><input class="sto-in" data-sp="${i}" maxlength="40" placeholder="Ціна" value="${escapeHtml(s.price || '')}"><button type="button" class="sto-btn sm" data-rm="${i}" aria-label="Прибрати">&times;</button></div>`).join('');
            sh.el.innerHTML = `
                <div class="sto-head"><h3>Сторінка закладу: редагування<div style="font-size:12.5px;color:var(--text-muted);font-weight:400;margin-top:2px;">${escapeHtml(m.name)}</div></h3><button type="button" class="sto-x" aria-label="Закрити">&times;</button></div>
                <div class="pw-edit">
                    <label>Про заклад</label><textarea class="sto-in" id="peAbout" maxlength="1500" rows="5">${escapeHtml(d.about || '')}</textarea>
                    <label>Телефони (кожен з нового рядка, до 5)</label><textarea class="sto-in" id="pePhones" rows="3">${escapeHtml((d.phones || []).join('\n'))}</textarea>
                    <label>Сайт (з https://)</label><input class="sto-in" id="peSite" maxlength="200" value="${escapeHtml(d.website || '')}">
                    <label>Години роботи</label><textarea class="sto-in" id="peHours" maxlength="300" rows="2">${escapeHtml(d.hours || '')}</textarea>
                    <label>Telegram / WhatsApp / Viber</label>
                    <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;"><input class="sto-in" id="peTg" maxlength="60" placeholder="@username" value="${escapeHtml(d.telegram || '')}"><input class="sto-in" id="peWa" maxlength="60" placeholder="+380..." value="${escapeHtml(d.whatsapp || '')}"><input class="sto-in" id="peVb" maxlength="60" placeholder="+380..." value="${escapeHtml(d.viber || '')}"></div>
                    <label>Послуги та ціни (до 30)</label><div id="peSvc">${rows()}</div>
                    <button type="button" class="sto-btn sm" id="peAdd"><i class="ti ti-plus"></i> Додати послугу</button>
                    <div class="sto-err" hidden></div>
                    <div style="display:flex;gap:8px;margin-top:14px;"><button type="button" class="sto-btn primary" id="peSave">Зберегти</button><button type="button" class="sto-btn" id="peCancel">Скасувати</button></div>
                </div>`;
            sh.el.querySelector('.sto-x').addEventListener('click', sh.close);
            const grab = () => { sh.el.querySelectorAll('[data-sn]').forEach(i => { svc[+i.dataset.sn].name = i.value; }); sh.el.querySelectorAll('[data-sp]').forEach(i => { svc[+i.dataset.sp].price = i.value; }); };
            const redraw = () => { sh.el.querySelector('#peSvc').innerHTML = rows(); wireRows(); };
            const wireRows = () => sh.el.querySelectorAll('[data-rm]').forEach(b => b.addEventListener('click', () => { grab(); svc.splice(+b.dataset.rm, 1); redraw(); }));
            wireRows();
            sh.el.querySelector('#peAdd').addEventListener('click', () => { grab(); if (svc.length < 30) { svc.push({ name: '', price: '' }); redraw(); } });
            sh.el.querySelector('#peCancel').addEventListener('click', view);
            sh.el.querySelector('#peSave').addEventListener('click', async (e) => {
                grab();
                const btn = e.currentTarget, err = sh.el.querySelector('.sto-err'), v = (id) => sh.el.querySelector('#' + id).value.trim();
                err.hidden = true; btn.disabled = true;
                const body = {
                    about: v('peAbout'), phones: v('pePhones').split('\n').map(s => s.trim()).filter(Boolean), website: v('peSite'), hours: v('peHours'),
                    telegram: v('peTg'), whatsapp: v('peWa'), viber: v('peVb'),
                    services: svc.filter(s => s.name.trim()).map(s => ({ name: s.name.trim(), price: (s.price || '').trim() })),
                };
                try {
                    const upd = await api('PUT', `/masters/${m.id}/details`, body);
                    Object.assign(m, upd);
                    Object.assign(d, upd.details || {});
                    showToast('Сторінку збережено');
                    view();
                } catch (ex) { err.textContent = ex.message || 'Не вдалося зберегти'; err.hidden = false; btn.disabled = false; }
            });
        };
        view();
    };

    // ---------------- статус СТО (лише власник сайту) ----------------
    window.openStoStatus = function (m) {
        const sh = sheet(false);
        sh.el.innerHTML = `<div class="sto-head"><h3>Статус закладу<div style="font-size:12.5px;color:var(--text-muted);font-weight:400;margin-top:2px;">${escapeHtml(m.name)}</div></h3><button type="button" class="sto-x" aria-label="Закрити">&times;</button></div>
            <label style="font-size:12.5px;color:var(--text-muted);">Тариф</label>
            <select class="sto-in" id="stTier"><option value="free"${m.tier !== 'partner' ? ' selected' : ''}>Безкоштовний</option><option value="partner"${m.tier === 'partner' ? ' selected' : ''}>Партнер (розширена сторінка)</option></select>
            <label style="display:block;font-size:12.5px;color:var(--text-muted);margin-top:10px;">Підтверджений власник (ім'я користувача; порожньо = зняти)</label>
            <input class="sto-in" id="stOwner" maxlength="60" value="${escapeHtml(m.owner || '')}" placeholder="Ім'я користувача на сайті">
            <div class="sto-err" hidden></div>
            <div style="display:flex;gap:8px;margin-top:14px;"><button type="button" class="sto-btn primary" id="stSave">Зберегти</button><button type="button" class="sto-btn" id="stCancel">Скасувати</button></div>
            <div style="font-size:12px;color:var(--text-hint);margin-top:10px;">Власник може редагувати сторінку й відповідати на відгуки. Спершу переконайтесь, що це справді його заклад (наприклад, зателефонуйте на вказаний номер).</div>`;
        sh.el.querySelector('.sto-x').addEventListener('click', sh.close);
        sh.el.querySelector('#stCancel').addEventListener('click', sh.close);
        sh.el.querySelector('#stSave').addEventListener('click', async (e) => {
            const btn = e.currentTarget, err = sh.el.querySelector('.sto-err');
            err.hidden = true; btn.disabled = true;
            try {
                const res = await api('PATCH', `/admin/masters/${m.id}`, { tier: sh.el.querySelector('#stTier').value, owner_name: sh.el.querySelector('#stOwner').value.trim() });
                m.tier = res.tier; m.owner = res.owner;
                showToast('Збережено. Оновіть сторінку, щоб побачити зміни на карті');
                sh.close();
            } catch (ex) { err.textContent = ex.message || 'Помилка'; err.hidden = false; btn.disabled = false; }
        });
    };

    // Посилання з адмінки/скарги: masters.html?sto=ID відкриває картку цього закладу
    document.addEventListener('DOMContentLoaded', () => {
        const id = parseInt(new URLSearchParams(location.search).get('sto'), 10);
        if (!id) return;
        let tries = 0;
        const t = setInterval(() => {
            const m = typeof mastersData !== 'undefined' && mastersData.find(x => x.id === id);
            if (m || ++tries > 25) { clearInterval(t); if (m && typeof showMasterCard === 'function') showMasterCard(m); }
        }, 300);
    });
})();
