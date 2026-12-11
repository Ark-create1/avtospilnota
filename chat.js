// chat.js — загальний чат АвтоСпільноти.
//
// Дані: повідомлення живуть на сервері (GET /chat, POST /chat). Поки що чат працює опитуванням
// (кожні кілька секунд питаємо лише нові повідомлення), пізніше це можна замінити на WebSocket,
// змінивши лише шар `chatApi` нижче. Ліміти частоти й довжини перевіряє сервер.
//
// Потребує з main.js: api, appState, openAuthModal, escapeHtml, getInitials.
// Підключається автоматично з main.js на всіх сторінках.

(function () {
    'use strict';

    if (window.__autospilnotaChatLoaded) return;
    window.__autospilnotaChatLoaded = true;

    const SEEN_KEY = 'autospilnota_chat_seen_v2';   // JSON { slug кімнати: id останнього прочитаного повідомлення }
    const ROOM_KEY = 'autospilnota_chat_room';       // остання відкрита кімната
    const POLL_ROOMS_MS = 12000;                     // як часто оновлюємо список кімнат і лічильники непрочитаних
    const MAX_LEN = 500;             // максимальна довжина повідомлення
    const POLL_VISIBLE_MS = 4000;    // як часто питаємо нові повідомлення, коли вкладка відкрита
    const POLL_HIDDEN_MS = 20000;    // ... і коли вкладка у фоні
    const GROUP_GAP_MS = 5 * 60 * 1000;
    const DAY_MS = 24 * 60 * 60 * 1000;

    // Де показувати іконку чату:
    //   'auto'   — у шапці на десктопі, плаваюча кнопка на телефоні (рекомендовано)
    //   'header' — завжди в шапці
    //   'fab'    — завжди плаваюча кнопка збоку
    const CHAT_ICON_MODE = 'auto';

    // ====================== ШАР ДАНИХ (chatApi): HTTP до бекенду ======================
    const subscribers = [];
    let rooms = [];                  // кімнати з GET /chat/rooms
    let threads = [];                // розмови з друзями з GET /dm/threads
    const extraDm = new Set();       // друзі, з якими розмову щойно відкрили (повідомлень ще немає)
    let markingRead = false;
    const DM_PREFIX = 'dm:';         // особиста розмова живе в тому ж інтерфейсі як «кімната» зі slug dm:Імʼя
    let roomsLoaded = false;
    let roomsPolledAt = 0;
    let roomSlug = '';               // поточна кімната
    try { roomSlug = localStorage.getItem(ROOM_KEY) || ''; } catch (e) { /* ignore */ }
    const stores = {};               // slug -> { cache, lastId, loaded, error }: у кожної кімнати свої повідомлення
    let pollTimer = null;
    let polling = false;
    let pollingRooms = false;

    function dmName(slug) { return slug && slug.startsWith(DM_PREFIX) ? slug.slice(DM_PREFIX.length) : ''; }
    function dmRooms() {
        const mk = (name, unread, lastId) => ({ slug: DM_PREFIX + name, title: name, description: 'Особисті повідомлення', icon: 'ti-user', read_only: false, dm: true, unread, last_id: lastId });
        const list = threads.map(t => mk(t.friend, t.unread || 0, t.last_id));
        extraDm.forEach(n => { if (!list.some(r => r.slug === DM_PREFIX + n)) list.push(mk(n, 0, 0)); });
        return list;
    }
    function allRooms() { return rooms.concat(dmRooms()); }
    // Повідомлення особистої розмови приходять у форматі {sender, recipient, ...}; інтерфейс чекає {author, ...}
    function normDm(m) { return { id: m.id, author: m.sender, text: m.text, timestamp: m.timestamp, read: m.read, dm: true }; }

    function store(slug) {
        return stores[slug] || (stores[slug] = { cache: [], lastId: 0, loaded: false, error: '' });
    }
    function cur() { return store(roomSlug); }

    function notify() {
        subscribers.forEach(cb => { try { cb(); } catch (e) { /* ignore */ } });
    }
    // Роль приходить із сервера вже після завантаження сторінки: перемальовуємо, щоб зʼявились кнопки модератора
    document.addEventListener('autospilnota:auth', () => notify());

    function readSeen() {
        try {
            const v = JSON.parse(localStorage.getItem(SEEN_KEY) || '{}');
            return v && typeof v === 'object' ? v : {};
        } catch (e) { return {}; }
    }
    function writeSeen(map) {
        try { localStorage.setItem(SEEN_KEY, JSON.stringify(map)); } catch (e) { /* ignore */ }
    }

    function mergeMessages(st, msgs) {
        let changed = false;
        msgs.forEach(m => {
            if (!st.cache.some(x => x.id === m.id)) {
                st.cache.push(m);
                changed = true;
            }
            if (m.id > st.lastId) st.lastId = m.id;
        });
        if (changed) st.cache.sort((a, b) => a.id - b.id);
        return changed;
    }

    // Список кімнат і непрочитані в інших кімнатах. Для кімнат, яких користувач ще не бачив, «прочитане» ставимо на
    // останнє повідомлення: нова людина не отримує лічильник на всю історію.
    async function pollRooms() {
        if (pollingRooms) return;
        pollingRooms = true;
        try {
            const seen = readSeen();
            const q = Object.keys(seen).map(k => `${k}:${seen[k]}`).join(',');
            const [list, thr] = await Promise.all([
                api('GET', '/chat/rooms' + (q ? '?seen=' + encodeURIComponent(q) : '')),
                appState.isLoggedIn ? api('GET', '/dm/threads').catch(() => threads) : Promise.resolve([])
            ]);
            threads = Array.isArray(thr) ? thr : [];
            let seenChanged = false;
            list.forEach(r => {
                if (!(r.slug in seen)) { seen[r.slug] = r.last_id; seenChanged = true; r.unread = 0; }
            });
            if (seenChanged) writeSeen(seen);
            rooms = list;
            roomsLoaded = true;
            roomsPolledAt = Date.now();
            if (!allRooms().some(r => r.slug === roomSlug)) roomSlug = rooms[0] ? rooms[0].slug : '';
            notify();
        } catch (e) {
            if (!roomsLoaded) {
                const st = cur();
                const changed = st.error !== e.message;
                st.error = e.message;
                if (changed) notify();
            }
        } finally {
            pollingRooms = false;
        }
    }

    async function pollMessages() {
        const slug = roomSlug;
        const st = store(slug);
        try {
            const dm = dmName(slug);
            let path;
            if (dm) {
                path = `/dm/${encodeURIComponent(dm)}?${st.lastId ? `after_id=${st.lastId}&` : ''}limit=100`;
            } else {
                const room = slug ? `room=${encodeURIComponent(slug)}&` : '';
                path = st.lastId ? `/chat?${room}after_id=${st.lastId}&limit=100` : `/chat?${room}limit=100`;
            }
            let msgs = await api('GET', path);
            if (dm) msgs = msgs.map(normDm);
            const hadError = !!st.error;
            st.error = '';
            const firstLoad = !st.loaded;
            st.loaded = true;
            if ((mergeMessages(st, msgs) || firstLoad || hadError) && slug === roomSlug) notify();
        } catch (e) {
            const changed = st.error !== e.message;
            st.error = e.message;
            if (changed && slug === roomSlug) notify();
        }
    }

    async function pollOnce() {
        if (polling) return;
        polling = true;
        try {
            if (!roomsLoaded) await pollRooms();
            const startedIn = roomSlug;
            await pollMessages();
            if (roomSlug !== startedIn) await pollMessages();   // кімнату перемкнули, поки йшов запит
            if (Date.now() - roomsPolledAt > POLL_ROOMS_MS) await pollRooms();
        } finally {
            polling = false;
        }
    }

    function schedulePoll() {
        clearTimeout(pollTimer);
        pollTimer = setTimeout(async () => {
            await pollOnce();
            schedulePoll();
        }, document.hidden ? POLL_HIDDEN_MS : POLL_VISIBLE_MS);
    }

    const chatApi = {
        getMessages() { return cur().cache; },
        removeMessage(id) { const st = cur(); st.cache = st.cache.filter(m => m.id !== id); notify(); },
        isLoaded() { return roomsLoaded && cur().loaded; },
        getError() { return cur().error; },

        // ----- кімнати -----
        getRooms() { return allRooms(); },                 // кімнати, потім особисті розмови (мають dm: true)
        getRoomSlug() { return roomSlug; },
        getRoom() { return allRooms().find(r => r.slug === roomSlug) || null; },
        isDm() { return !!dmName(roomSlug); },
        openDm(name) {
            if (!name) return;
            if (!threads.some(t => t.friend === name)) extraDm.add(name);
            const slug = DM_PREFIX + name;
            if (slug !== roomSlug) this.setRoom(slug);
        },
        canWrite() {
            const r = this.getRoom();
            return !!r && (!r.read_only || isStaff());
        },
        // ----- кімнати користувачів -----
        async createRoom(title, description, isPrivate) {
            const r = await api('POST', '/chat/rooms', { title, description, is_private: !!isPrivate });
            r.last_id = 0; r.unread = 0;
            rooms = rooms.concat([r]);
            const seen = readSeen(); seen[r.slug] = 0; writeSeen(seen);
            this.setRoom(r.slug);
            pollRooms();
            return r;
        },
        roomMembers(slug) { return api('GET', `/chat/rooms/${encodeURIComponent(slug)}/members`); },
        addMember(slug, name) { return api('POST', `/chat/rooms/${encodeURIComponent(slug)}/members`, { name }); },
        removeMember(slug, name) { return api('DELETE', `/chat/rooms/${encodeURIComponent(slug)}/members/${encodeURIComponent(name)}`); },
        async deleteRoom(slug) { await api('DELETE', `/chat/rooms/${encodeURIComponent(slug)}`); this.forgetRoom(slug); },
        forgetRoom(slug) {      // кімнати більше немає для цього користувача (видалена або він вийшов)
            rooms = rooms.filter(r => r.slug !== slug);
            if (roomSlug === slug) {
                roomSlug = rooms[0] ? rooms[0].slug : '';
                try { localStorage.setItem(ROOM_KEY, roomSlug); } catch (e) { /* ignore */ }
            }
            notify();
            pollOnce();
        },
        setRoom(slug) {
            if (!slug || slug === roomSlug || !allRooms().some(r => r.slug === slug)) return;
            roomSlug = slug;
            try { localStorage.setItem(ROOM_KEY, slug); } catch (e) { /* ignore */ }
            notify();            // одразу показуємо збережене з кешу кімнати (або «Завантаження…»)
            pollOnce();
        },
        // Непрочитані: у поточній кімнаті рахуємо з кешу, в інших беремо з сервера (?seen=)
        unreadFor(slug) {
            const me = currentUser();
            if (slug === roomSlug) {
                if (dmName(slug)) return cur().cache.filter(m => m.author !== me && !m.read).length;
                const seen = readSeen()[slug] || 0;
                return cur().cache.filter(m => m.id > seen && m.author !== me).length;
            }
            const r = allRooms().find(x => x.slug === slug);
            return r ? (r.unread || 0) : 0;
        },
        unreadElsewhere() {
            return allRooms().reduce((n, r) => n + (r.slug === roomSlug ? 0 : (r.unread || 0)), 0);
        },

        // Повертає { ok: true } або { ok: false, error: '...' }
        async send(rawText) {
            const text = String(rawText || '').replace(/\s+/g, ' ').trim();
            if (!text) return { ok: false, error: 'Напишіть повідомлення' };
            if (text.length > MAX_LEN) return { ok: false, error: `Не більше ${MAX_LEN} символів` };
            if (!this.canWrite()) return { ok: false, error: 'У цій кімнаті пишуть лише модератори й адміністрація' };
            const slug = roomSlug;
            const dm = dmName(slug);
            try {
                let msg;
                if (dm) msg = normDm(await api('POST', `/dm/${encodeURIComponent(dm)}`, { text }));
                else msg = await api('POST', '/chat', { text, room: slug });
                mergeMessages(store(slug), [msg]);
                notify();
                return { ok: true };
            } catch (e) {
                return { ok: false, error: e.message };
            }
        },

        refresh() { return pollOnce(); },

        subscribe(cb) {
            subscribers.push(cb);
            return () => {
                const i = subscribers.indexOf(cb);
                if (i >= 0) subscribers.splice(i, 1);
            };
        },

        getSeen() {
            return readSeen()[roomSlug] || 0;
        },

        markSeen() {
            const st = cur();
            const dm = dmName(roomSlug);
            if (dm) {   // особисті: прочитане зберігає сервер (read_at), а не localStorage
                const me = currentUser();
                const unread = st.cache.filter(m => m.author !== me && !m.read);
                if (unread.length && !markingRead) {
                    markingRead = true;
                    api('POST', `/dm/${encodeURIComponent(dm)}/read`)
                        .then(() => {
                            unread.forEach(m => { m.read = true; });
                            const t = threads.find(x => x.friend === dm);
                            if (t) t.unread = 0;
                            notify();
                        })
                        .catch(() => { /* спробуємо наступного разу */ })
                        .finally(() => { markingRead = false; });
                }
                return;
            }
            if (!st.lastId || !roomSlug) return;
            const seen = readSeen();
            if ((seen[roomSlug] || 0) < st.lastId) { seen[roomSlug] = st.lastId; writeSeen(seen); }
            const r = rooms.find(x => x.slug === roomSlug);
            if (r) r.unread = 0;
        }
    };

    // ====================== ДОПОМІЖНЕ ======================
    function currentUser() {
        return appState.isLoggedIn ? appState.currentUser : null;
    }

    function pad(n) { return n < 10 ? '0' + n : String(n); }

    function formatTime(ts) {
        const d = new Date(ts);
        return pad(d.getHours()) + ':' + pad(d.getMinutes());
    }

    function dayKey(ts) {
        const d = new Date(ts);
        return d.getFullYear() + '-' + d.getMonth() + '-' + d.getDate();
    }

    function dayLabel(ts) {
        const today = new Date();
        const yesterday = new Date(Date.now() - DAY_MS);
        const k = dayKey(ts);
        if (k === dayKey(today.getTime())) return 'Сьогодні';
        if (k === dayKey(yesterday.getTime())) return 'Вчора';
        const d = new Date(ts);
        return pad(d.getDate()) + '.' + pad(d.getMonth() + 1) + '.' + d.getFullYear();
    }

    // ====================== СТИЛІ ======================
    function injectStyles() {
        if (document.getElementById('chatStyles')) return;
        const css = `
            .chat-dock { }
            .chat-list { overscroll-behavior: contain; }
            .chat-list .msg-bubble { overflow-wrap: anywhere; word-break: break-word; }
            .chat-list .msg-wrap.grouped { margin-top: -6px; }
            .chat-list .msg-wrap { position: relative; }
            .chat-list .msg-del { position: absolute; top: 0; right: 0; width: 24px; height: 24px; border: none; border-radius: 6px; background: var(--bg-card); color: var(--red); font-size: 12px; cursor: pointer; opacity: 0; box-shadow: 0 1px 4px rgba(0,0,0,0.15); }
            .chat-list .msg-wrap:hover .msg-del, .chat-list .msg-del:focus { opacity: 1; }
            @media (hover: none) { .chat-list .msg-del { opacity: 0.7; } }
            .chat-list .msg-wrap { position: relative; }
            .chat-list .msg-wrap .report-btn { position: absolute; top: 0; padding: 3px 5px; background: var(--bg-card); box-shadow: 0 1px 4px rgba(0,0,0,0.15); opacity: 0; }
            .chat-list .msg-wrap:not(.me) .report-btn { right: 0; }
            .chat-list .msg-wrap.me .report-btn { display: none; }
            .chat-list .msg-wrap:hover .report-btn, .chat-list .msg-wrap .report-btn:focus-visible { opacity: 1; }
            @media (hover: none) { .chat-list .msg-wrap .report-btn { opacity: 0.6; } }
            .chat-list .msg-wrap .report-btn i { font-size: 14px; }
            .chat-list .msg-wrap:has(.msg-del) .report-btn { right: 28px; }
            .chat-day { display: flex; align-items: center; justify-content: center; margin: 4px 0; }
            .chat-day span {
                font-size: 10.5px; color: var(--text-hint); background: var(--bg);
                border-radius: 20px; padding: 2px 10px;
            }
            .chat-empty { text-align: center; color: var(--text-hint); font-size: 12.5px; padding: 24px 12px; }
            .chat-hint { min-height: 0; font-size: 11.5px; color: var(--red); padding: 0 14px; }
            .chat-hint:not(:empty) { padding: 4px 14px 0; }
            .chat-newbtn {
                align-self: center; margin: 0 0 6px; border: none; cursor: pointer;
                background: var(--text); color: #fff; font-size: 11.5px; font-weight: 600;
                font-family: 'Manrope', sans-serif; padding: 5px 12px; border-radius: 20px;
                box-shadow: 0 2px 10px rgba(0,0,0,0.2);
            }

            /* Плаваюча панель чату (усі сторінки, крім головної на десктопі) */
            .chat-float {
                position: fixed; right: 20px; bottom: 88px; z-index: 1250;
                width: 360px; height: min(560px, calc(100vh - 120px));
                display: none; flex-direction: column;
                background: var(--bg-card); border: 1px solid var(--border); border-radius: 16px;
                box-shadow: 0 16px 48px rgba(0,0,0,0.22); overflow: hidden;
            }
            .chat-float.open { display: flex; }
            .chat-float .chat-msgs { max-height: none; flex: 1 1 auto; min-height: 0; }
            .chat-float .chat-close-btn { display: inline-flex; align-items: center; justify-content: center; min-width: 36px; min-height: 36px; margin-left: auto; }
            .chat-fab-live { display: flex; bottom: 24px; z-index: 1200; }
            @media (max-width: 900px) { .chat-fab-live { bottom: calc(74px + env(safe-area-inset-bottom, 0px)); } }
            .chat-sheet-overlay { z-index: 1240; }
            body.has-chat-dock .chat-fab-live { display: none; }

            /* Розгорнутий чат: вікно по центру поверх сторінки (лише ПК) */
            .chat-expand-btn {
                display: none; margin-left: 8px; align-items: center; justify-content: center;
                width: 30px; height: 30px; border: none; border-radius: 8px; cursor: pointer;
                background: none; color: var(--text-muted); font-size: 16px;
            }
            .chat-expand-btn:hover { background: var(--bg); color: var(--text); }
            .chat-expanded-backdrop { display: none; position: fixed; inset: 0; z-index: 1255; background: rgba(20,20,20,0.45); }
            .chat-expanded-backdrop.show { display: block; }
            .chat-expanded {
                position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%); z-index: 1260;
                width: min(960px, 92vw); height: min(760px, 86vh);
                display: none; flex-direction: column;
                background: var(--bg-card); border: 1px solid var(--border); border-radius: 16px;
                box-shadow: 0 24px 64px rgba(0,0,0,0.3); overflow: hidden;
            }
            .chat-expanded.open { display: flex; animation: chatExpandIn 0.16s ease-out; }
            .chat-expanded .chat-msgs { max-height: none; flex: 1 1 auto; min-height: 0; padding: 16px 24px; }
            .chat-expanded .chat-input-area { padding-left: 24px; padding-right: 24px; }
            .chat-expanded .chat-close-btn { display: inline-flex; align-items: center; justify-content: center; min-width: 36px; min-height: 36px; margin-left: 8px; }
            @keyframes chatExpandIn { from { opacity: 0; transform: translate(-50%, -48%) scale(0.98); } to { opacity: 1; transform: translate(-50%, -50%) scale(1); } }
            @media (prefers-reduced-motion: reduce) { .chat-expanded.open { animation: none; } }
            @media (min-width: 901px) {
                .chat-expand-btn { display: inline-flex; }
                .chat-head .chat-expand-btn + .chat-close-btn { margin-left: 4px; }
            }
            @media (max-width: 900px) { .chat-expanded, .chat-expanded-backdrop { display: none !important; } }

            /* Іконка чату в шапці */
            .chat-header-btn { display: none; position: relative; min-width: 40px; align-items: center; justify-content: center; }
            .chat-header-badge {
                position: absolute; top: -5px; right: -5px; min-width: 17px; height: 17px; padding: 0 4px;
                border-radius: 9px; background: var(--red); color: #fff; font-size: 10px; font-weight: 700;
                align-items: center; justify-content: center; box-sizing: border-box;
            }
            body.chat-icon-header .chat-header-btn { display: inline-flex; }
            body.chat-icon-header .chat-fab-live { display: none !important; }
            body.chat-icon-fab .chat-header-btn { display: none !important; }

            @media (min-width: 901px) {
                .chat-sheet-overlay { display: none !important; }
                body.chat-icon-auto .chat-header-btn { display: inline-flex; }
                body.chat-icon-auto .chat-fab-live { display: none !important; }
                /* на головній чат і так стоїть у колонці */
                body.has-chat-dock .chat-header-btn { display: none !important; }
                /* з шапки панель випадає під іконкою */
                body.chat-icon-header .chat-float, body.chat-icon-auto .chat-float {
                    top: 64px; bottom: auto; right: 20px; height: min(560px, calc(100vh - 90px));
                }
            }

            /* Телефон: чат — нижня шторка */
            @media (max-width: 900px) {
                body.has-chat-dock .chat-fab-live { display: flex; }
                .chat-dock { display: none !important; }
                .chat-float {
                    left: 0; right: 0; bottom: 0; width: auto;
                    height: 78vh; height: 78dvh; max-height: calc(100vh - 56px);
                    border-radius: 16px 16px 0 0; border-left: none; border-right: none; border-bottom: none;
                }
                .chat-float .chat-input-area { padding-bottom: calc(10px + env(safe-area-inset-bottom, 0px)); }
            }

            /* Кімнати чату: на вузьких панелях горизонтальний ряд, у розгорнутому чаті бічна колонка як у Discord */
            .chat-rooms {
                flex: 0 0 auto; display: none; flex-direction: column; gap: 4px; overflow-y: auto; max-height: 55%; padding: 8px 10px;
                border-bottom: 1px solid var(--border); background: var(--bg-card);
            }
            .chat-rooms.open { display: flex; }
            .chat-rooms .chat-room { border-radius: 10px; width: 100%; padding: 8px 10px; font-size: 13.5px; }
            .chat-rooms .chat-room .cr-dot, .chat-rooms .chat-room .cr-lock { margin-left: auto; }
            .chat-rooms .chat-rooms-sep { align-self: stretch; border-left: none; margin: 8px 0 0; padding: 8px 4px 0; border-top: 1px solid var(--border); }
            .chat-rooms .chat-rooms-hint { font-size: 12px; color: var(--text-hint); padding: 2px 4px 4px; }
            .chat-rooms a.chat-room { text-decoration: none; }
            .chat-rooms-toggle {
                position: relative; display: inline-flex; align-items: center; justify-content: center; gap: 2px;
                min-width: 36px; min-height: 36px; border: 1px solid var(--border); background: var(--bg); color: var(--text);
                border-radius: 10px; cursor: pointer; padding: 0 8px; font: inherit;
            }
            .chat-rooms-toggle i { font-size: 16px; transition: transform .15s; }
            .chat-rooms-toggle[aria-expanded="true"] i { transform: rotate(180deg); }
            .chat-rooms-toggle .cr-dot {
                position: absolute; top: -5px; right: -5px; min-width: 17px; height: 17px; padding: 0 4px; border-radius: 9px;
                background: var(--red); color: #fff; font-size: 10px; font-weight: 700; display: inline-flex;
                align-items: center; justify-content: center; box-sizing: border-box;
            }
            .chat-rooms-toggle .cr-dot[hidden] { display: none; }
            .chat-expanded .chat-rooms-toggle { display: none; }
            .chat-rooms-tools { display: flex; gap: 6px; margin-bottom: 6px; }
            .chat-rooms-search {
                flex: 1; min-width: 0; padding: 8px 10px; border: 1px solid var(--border); border-radius: 10px;
                background: var(--bg); color: var(--text); font: inherit; font-size: 13px;
            }
            .chat-rooms-new {
                flex: 0 0 auto; min-width: 36px; border: 1px solid var(--border); background: var(--bg); color: var(--red);
                border-radius: 10px; cursor: pointer; font: inherit; font-size: 16px; padding: 0 10px;
            }
            .chat-rooms-list { display: flex; flex-direction: column; gap: 4px; }
            .chat-rooms button.chat-rooms-sep { display: flex; align-items: center; gap: 6px; width: 100%; background: none; border: none; border-top: none; cursor: pointer; font: inherit; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--text-hint); text-align: left; margin: 6px 0 0; padding: 8px 4px 4px; }
            .chat-rooms button.chat-rooms-sep:hover { color: var(--text); }
            .chat-rooms button.chat-rooms-sep .fold-ic { font-size: 14px; transition: transform .15s; }
            .chat-rooms button.chat-rooms-sep[aria-expanded="false"] .fold-ic { transform: rotate(-90deg); }
            .chat-rooms button.chat-rooms-sep .fold-n { margin-left: auto; font-weight: 600; text-transform: none; letter-spacing: 0; }
            .chat-rooms button.chat-rooms-sep .cr-dot { margin-left: 6px; }
            .chat-manage-btn {
                display: inline-flex; align-items: center; justify-content: center; min-width: 32px; min-height: 32px;
                border: none; background: transparent; color: var(--text-hint); cursor: pointer; border-radius: 8px; font-size: 18px;
            }
            .chat-manage-btn[hidden] { display: none; }
            .chat-modal-ov { position: fixed; inset: 0; z-index: 3000; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; padding: 16px; }
            .chat-modal { background: var(--bg-card); color: var(--text); border: 1px solid var(--border); border-radius: 14px; padding: 16px; width: min(420px, 100%); max-height: 85vh; overflow-y: auto; box-sizing: border-box; }
            .chat-modal h3 { margin: 0 0 10px; font-size: 17px; }
            .chat-modal label { display: block; font-size: 13px; margin-bottom: 10px; }
            .chat-modal .cm-in { display: block; width: 100%; box-sizing: border-box; margin-top: 4px; padding: 9px 11px; border: 1px solid var(--border); border-radius: 10px; background: var(--bg); color: var(--text); font: inherit; font-size: 14px; }
            .chat-modal .cm-row { display: flex; gap: 8px; align-items: flex-start; }
            .chat-modal .cm-err { color: var(--red); font-size: 13px; margin-bottom: 8px; }
            .chat-modal .cm-muted { color: var(--text-hint); font-size: 12px; margin-bottom: 8px; }
            .chat-modal .cm-actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
            .chat-modal .cm-btn { padding: 8px 14px; border: 1px solid var(--border); background: var(--bg); color: var(--text); border-radius: 10px; cursor: pointer; font: inherit; font-size: 13px; }
            .chat-modal .cm-primary { background: var(--red); border-color: var(--red); color: #fff; }
            .chat-modal .cm-danger { color: var(--red); border-color: var(--red); }
            .chat-modal .cm-member { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 6px 0; border-bottom: 1px solid var(--border); font-size: 14px; }
            .chat-room {
                flex: 0 0 auto; display: inline-flex; align-items: center; gap: 5px; position: relative;
                border: 1px solid var(--border); background: var(--bg); color: var(--text); border-radius: 999px;
                padding: 5px 11px; font: inherit; font-size: 12.5px; line-height: 1.2; cursor: pointer; white-space: nowrap;
            }
            .chat-room i { font-size: 14px; color: var(--text-hint); }
            .chat-room:hover { border-color: var(--red); }
            .chat-room.active { background: var(--red); border-color: var(--red); color: #fff; font-weight: 600; }
            .chat-room.active i { color: #fff; }
            .chat-room .cr-dot {
                min-width: 17px; height: 17px; padding: 0 4px; border-radius: 9px; background: var(--red); color: #fff;
                font-size: 10px; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; box-sizing: border-box;
            }
            .chat-head .chat-title { font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
            .chat-readonly {
                display: none; flex: 0 0 auto; align-items: center; gap: 6px; padding: 12px 14px; font-size: 12.5px;
                color: var(--text-hint); border-top: 1px solid var(--border); background: var(--bg);
            }
            .chat-readonly.show { display: flex; }
            .chat-head .online-count.dm-hidden { display: none !important; }
            .chat-rooms-sep {
                flex: 0 0 auto; align-self: center; font-size: 10.5px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase;
                color: var(--text-hint); padding: 0 4px 0 8px; border-left: 1px solid var(--border); margin-left: 4px;
            }

            @media (min-width: 901px) {
                .chat-expanded.open { display: grid; grid-template-columns: 220px minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr) auto auto auto; }
                .chat-expanded .chat-rooms {
                    display: flex; max-height: none;
                    grid-column: 1; grid-row: 1 / -1; flex-direction: column; overflow-x: hidden; overflow-y: auto;
                    border-bottom: none; border-right: 1px solid var(--border); padding: 12px 10px; gap: 4px; background: var(--bg);
                }
                .chat-expanded .chat-room { border: none; border-radius: 10px; background: none; padding: 9px 10px; font-size: 13.5px; width: 100%; }
                .chat-expanded .chat-room:hover { background: var(--bg-card); }
                .chat-expanded .chat-room.active { background: var(--red); }
                .chat-expanded .chat-room .cr-dot { margin-left: auto; }
                .chat-expanded .chat-room .cr-lock { margin-left: auto; }
                .chat-expanded .chat-rooms-sep { align-self: stretch; border-left: none; margin: 10px 0 2px; padding: 8px 10px 0; border-top: 1px solid var(--border); }
                .chat-expanded .chat-head { grid-column: 2; grid-row: 1; }
                .chat-expanded .chat-msgs { grid-column: 2; grid-row: 2; }
                .chat-expanded .chat-newbtn { grid-column: 2; grid-row: 3; }
                .chat-expanded .chat-hint { grid-column: 2; grid-row: 4; }
                .chat-expanded .chat-input-area, .chat-expanded .chat-readonly { grid-column: 2; grid-row: 5; }
            }
        `;
        const style = document.createElement('style');
        style.id = 'chatStyles';
        style.textContent = css;
        document.head.appendChild(style);
    }

    // ====================== ІНТЕРФЕЙС ======================
        // ----- згортання груп кімнат (запам'ятовується на цьому пристрої) -----
    const FOLD_KEY = 'autospilnota_chat_folds';
    function getFolds() {
        try { return JSON.parse(localStorage.getItem(FOLD_KEY) || '{}') || {}; } catch (e) { return {}; }
    }
    function toggleFold(key) {
        const f = getFolds();
        f[key] = !f[key];
        try { localStorage.setItem(FOLD_KEY, JSON.stringify(f)); } catch (e) { /* ignore */ }
    }

    // ----- вікна кімнат користувачів -----
    function chatModal(html) {
        const ov = document.createElement('div');
        ov.className = 'chat-modal-ov';
        ov.innerHTML = `<div class="chat-modal" role="dialog" aria-modal="true">${html}</div>`;
        const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
        const onKey = (e) => { if (e.key === 'Escape') close(); };
        ov.addEventListener('mousedown', (e) => { if (e.target === ov) close(); });
        document.addEventListener('keydown', onKey);
        document.body.appendChild(ov);
        return { el: ov.firstElementChild, close };
    }

    function openCreateRoom() {
        if (!appState.isLoggedIn) { showToast('Увійдіть, щоб створити кімнату', 'error'); return; }
        const m = chatModal(`
            <h3>Нова кімната</h3>
            <label>Назва<input class="cm-in" data-f="title" maxlength="40" placeholder="Наприклад, Skoda Octavia клуб"></label>
            <label>Опис (необов'язково)<input class="cm-in" data-f="desc" maxlength="120"></label>
            <label class="cm-row"><input type="radio" name="cmType" value="open" checked><span><b>Відкрита.</b> Її бачать усі, читають усі, писати можуть ті, хто увійшов.</span></label>
            <label class="cm-row"><input type="radio" name="cmType" value="private"><span><b>Закрита.</b> Її бачать лише учасники. Додавати можна тільки своїх друзів.</span></label>
            <div class="cm-muted">До 3 власних кімнат на людину.</div>
            <div class="cm-err" hidden></div>
            <div class="cm-actions"><button type="button" class="cm-btn" data-x>Скасувати</button><button type="button" class="cm-btn cm-primary" data-ok>Створити</button></div>`);
        const q = (s) => m.el.querySelector(s);
        q('[data-x]').addEventListener('click', m.close);
        q('[data-ok]').addEventListener('click', async (e) => {
            const err = q('.cm-err');
            err.hidden = true;
            const title = q('[data-f="title"]').value.trim();
            if (title.length < 2) { err.textContent = 'Назва має містити хоча б 2 символи'; err.hidden = false; return; }
            const okBtn = e.currentTarget;
            okBtn.disabled = true;
            try {
                await chatApi.createRoom(title, q('[data-f="desc"]').value.trim(), q('input[name="cmType"]:checked').value === 'private');
                m.close();
                showToast('Кімнату створено');
            } catch (ex) {
                err.textContent = ex.message || 'Не вдалося створити кімнату'; err.hidden = false;
                okBtn.disabled = false;
            }
        });
        q('[data-f="title"]').focus();
    }

    async function openManageRoom(room) {
        const me = currentUser();
        const m = chatModal(`<h3>${escapeHtml(room.title)}</h3><div class="cm-muted">Завантаження...</div>`);
        const draw = (info) => {
            const isOwner = room.mine;
            const members = info.members || [];
            m.el.innerHTML = `
                <h3><i class="ti ${escapeHtml(room.icon || 'ti-hash')}"></i> ${escapeHtml(room.title)}</h3>
                <div class="cm-muted">${info.is_private ? 'Закрита кімната' : 'Відкрита кімната'}${info.owner ? ' · власник: ' + escapeHtml(info.owner) : ''}</div>
                ${room.description ? `<div style="font-size:13px; margin-bottom:10px;">${escapeHtml(room.description)}</div>` : ''}
                ${info.is_private ? `<div style="font-weight:600; font-size:13px; margin-bottom:4px;">Учасники (${members.length})</div>` +
                    members.map(n => `<div class="cm-member"><span>${escapeHtml(n)}${n === info.owner ? ' (власник)' : ''}</span>` +
                        (isOwner && n !== info.owner ? `<button type="button" class="cm-btn cm-danger" data-rm="${escapeHtml(n)}">Прибрати</button>` : '') + '</div>').join('') : ''}
                ${info.is_private && isOwner ? `<label style="margin-top:10px;">Додати друга за ім'ям<input class="cm-in" data-f="add" maxlength="60" placeholder="Ім'я друга"></label>
                    <button type="button" class="cm-btn cm-primary" data-add>Додати</button>` : ''}
                <div class="cm-err" hidden></div>
                <div class="cm-actions" style="margin-top:14px;">
                    ${info.is_private && !isOwner ? '<button type="button" class="cm-btn cm-danger" data-leave>Вийти з кімнати</button>' : ''}
                    ${isOwner || isStaff() ? '<button type="button" class="cm-btn cm-danger" data-del>Видалити кімнату</button>' : ''}
                    <button type="button" class="cm-btn" data-x>Закрити</button>
                </div>`;
            const q = (s) => m.el.querySelector(s);
            const fail = (ex) => { const e = q('.cm-err'); e.textContent = ex.message || 'Помилка'; e.hidden = false; };
            q('[data-x]').addEventListener('click', m.close);
            m.el.querySelectorAll('[data-rm]').forEach(b => b.addEventListener('click', async () => {
                try { draw(await chatApi.removeMember(room.slug, b.dataset.rm)); } catch (ex) { fail(ex); }
            }));
            const add = q('[data-add]');
            if (add) add.addEventListener('click', async () => {
                const name = q('[data-f="add"]').value.trim();
                if (!name) return;
                try { draw(await chatApi.addMember(room.slug, name)); } catch (ex) { fail(ex); }
            });
            const leave = q('[data-leave]');
            if (leave) leave.addEventListener('click', async () => {
                try { await chatApi.removeMember(room.slug, me); chatApi.forgetRoom(room.slug); m.close(); } catch (ex) { fail(ex); }
            });
            const del = q('[data-del]');
            if (del) del.addEventListener('click', async () => {
                if (!confirm('Видалити кімнату разом з усіма повідомленнями? Це незворотно.')) return;
                try { await chatApi.deleteRoom(room.slug); m.close(); showToast('Кімнату видалено'); } catch (ex) { fail(ex); }
            });
        };
        try { draw(await chatApi.roomMembers(room.slug)); }
        catch (ex) { m.el.innerHTML = `<h3>${escapeHtml(room.title)}</h3><div class="cm-err">${escapeHtml(ex.message || 'Помилка')}</div><div class="cm-actions"><button type="button" class="cm-btn" data-x>Закрити</button></div>`; m.el.querySelector('[data-x]').addEventListener('click', m.close); }
    }

class ChatView {
        constructor(root, opts) {
            this.root = root;
            this.opts = opts || {};
            this.firstRender = true;
            this.lastCount = 0;
            this.pending = 0;
            this.hintTimer = null;
            this.build();
            this.unsubscribe = chatApi.subscribe(() => this.render());
            this.render();
        }

        build() {
            this.root.innerHTML = `
                <div class="chat-head">
                    <button class="chat-rooms-toggle" type="button" aria-label="Кімнати та особисті розмови" aria-expanded="false" title="Кімнати та особисті"><i class="ti ti-chevron-down"></i><span class="cr-dot" hidden></span></button>
                    <span class="chat-title">Чат</span>
                    <div class="online-count" title="Учасників, що писали за останню добу">
                        <div class="online-dot"></div><span class="chat-active-count">0</span> за добу
                    </div>
                    <button class="chat-manage-btn" type="button" hidden aria-label="Про кімнату" title="Про кімнату, учасники"><i class="ti ti-dots"></i></button>
                    ${this.opts.onExpand ? '<button class="chat-expand-btn" type="button" aria-label="Розгорнути чат" title="Розгорнути"><i class="ti ti-arrows-maximize"></i></button>' : ''}
                    ${this.opts.closable ? '<button class="chat-sheet-close chat-close-btn" type="button" aria-label="Закрити чат"><i class="ti ti-x"></i></button>' : ''}
                </div>
                <div class="chat-rooms" role="tablist" aria-label="Кімнати чату"></div>
                <div class="chat-msgs chat-list" role="log" aria-live="polite"></div>
                <button class="chat-newbtn" type="button" style="display:none;"></button>
                <div class="chat-hint" role="status"></div>
                <div class="chat-readonly" role="note"><i class="ti ti-lock"></i><span>У цій кімнаті пишуть лише модератори й адміністрація</span></div>
                <div class="chat-input-area">
                    <input type="text" class="chat-text" maxlength="${MAX_LEN}" placeholder="Написати повідомлення..." autocomplete="off">
                    <button class="chat-send chat-send-btn" type="button" aria-label="Надіслати"><i class="ti ti-send"></i></button>
                </div>
            `;
            this.list = this.root.querySelector('.chat-list');
            this.list.addEventListener('click', async (e) => {
                const b = e.target.closest('[data-del]');
                if (!b) return;
                const id = parseInt(b.dataset.del, 10);
                if (await moderateDelete('chat', id)) chatApi.removeMessage(id);
            });
            this.roomsEl = this.root.querySelector('.chat-rooms');
            this.roomsEl.innerHTML = '<div class="chat-rooms-tools"><input type="search" class="chat-rooms-search" placeholder="Пошук чатів..." aria-label="Пошук чатів" autocomplete="off">' +
                '<button type="button" class="chat-rooms-new" title="Створити кімнату" aria-label="Створити кімнату"><i class="ti ti-plus"></i></button></div><div class="chat-rooms-list"></div>';
            this.listEl = this.roomsEl.querySelector('.chat-rooms-list');
            this.filter = '';
            this.roomsEl.querySelector('.chat-rooms-search').addEventListener('input', (e) => { this.filter = e.target.value; this.renderRooms(); });
            this.roomsEl.querySelector('.chat-rooms-new').addEventListener('click', () => openCreateRoom());
            this.manageBtn = this.root.querySelector('.chat-manage-btn');
            this.manageBtn.addEventListener('click', () => { const r = chatApi.getRoom(); if (r && r.user_room) openManageRoom(r); });
            this.titleEl = this.root.querySelector('.chat-title');
            this.readonlyEl = this.root.querySelector('.chat-readonly');
            this.inputAreaEl = this.root.querySelector('.chat-input-area');
            this.toggleEl = this.root.querySelector('.chat-rooms-toggle');
            this.toggleDot = this.toggleEl.querySelector('.cr-dot');
            this.toggleEl.addEventListener('click', () => this.setRoomsOpen(!this.roomsEl.classList.contains('open')));
            this.roomsEl.addEventListener('click', (e) => {
                const fold = e.target.closest('[data-fold]');
                if (fold) { toggleFold(fold.dataset.fold); this.renderRooms(); return; }
                const b = e.target.closest('[data-room]');
                if (b) {
                    chatApi.setRoom(b.dataset.room);
                    this.setRoomsOpen(false);       // вибрали кімнату: список згортається
                }
            });
            this.input = this.root.querySelector('.chat-text');
            this.sendBtn = this.root.querySelector('.chat-send-btn');
            this.hintEl = this.root.querySelector('.chat-hint');
            this.newBtn = this.root.querySelector('.chat-newbtn');
            this.countEl = this.root.querySelector('.chat-active-count');

            this.sendBtn.addEventListener('click', () => this.send());
            this.input.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' && !e.isComposing) {
                    e.preventDefault();
                    this.send();
                }
            });
            this.newBtn.addEventListener('click', () => this.scrollToBottom());
            this.list.addEventListener('scroll', () => {
                if (this.nearBottom()) this.hideNewBtn();
            });
            const closeBtn = this.root.querySelector('.chat-close-btn');
            if (closeBtn && this.opts.onClose) closeBtn.addEventListener('click', this.opts.onClose);
            const expandBtn = this.root.querySelector('.chat-expand-btn');
            if (expandBtn && this.opts.onExpand) expandBtn.addEventListener('click', this.opts.onExpand);
        }

        setRoomsOpen(open) {
            this.roomsEl.classList.toggle('open', !!open);
            this.toggleEl.setAttribute('aria-expanded', open ? 'true' : 'false');
        }

        nearBottom() {
            return this.list.scrollHeight - this.list.scrollTop - this.list.clientHeight < 60;
        }

        scrollToBottom() {
            this.list.scrollTop = this.list.scrollHeight;
            this.hideNewBtn();
        }

        hideNewBtn() {
            this.pending = 0;
            this.newBtn.style.display = 'none';
        }

        setHint(text) {
            const stick = this.nearBottom();
            this.hintEl.textContent = text;
            if (stick) this.list.scrollTop = this.list.scrollHeight;
        }

        hint(text) {
            this.setHint(text);
            clearTimeout(this.hintTimer);
            this.hintTimer = setTimeout(() => this.setHint(''), 3500);
        }

        async send() {
            if (!appState.isLoggedIn) {
                this.hint('Увійдіть, щоб писати в чаті');
                openAuthModal();
                return;
            }
            if (this.sending) return;
            this.sending = true;
            this.sendBtn.disabled = true;
            const res = await chatApi.send(this.input.value);
            this.sending = false;
            this.sendBtn.disabled = false;
            if (!res.ok) {
                this.hint(res.error);
                return;
            }
            this.input.value = '';
            this.setHint('');
            this.forceStick = true;
            this.render();
            this.scrollToBottom();
        }

        // Ряд кімнат. Перемальовуємо лише коли щось змінилось, щоб не збивати горизонтальну прокрутку.
        renderRooms() {
            const all = chatApi.getRooms();
            const cur = chatApi.getRoomSlug();
            const other = chatApi.unreadElsewhere();
            this.toggleDot.hidden = other <= 0;
            this.toggleDot.textContent = other > 9 ? '9+' : String(other);
            const f = (this.filter || '').trim().toLowerCase();
            const folds = getFolds();
            const sig = cur + '|' + f + '|' + JSON.stringify(folds) + '|' + (appState.isLoggedIn ? 1 : 0) + '|' + all.map(r => `${r.slug}:${r.title}:${r.read_only}:${r.dm ? 1 : 0}:${r.is_private ? 1 : 0}:${chatApi.unreadFor(r.slug)}`).join(',');
            if (sig === this.roomsSig) return;
            this.roomsSig = sig;
            const list = f ? all.filter(r => `${r.title} ${r.description || ''} ${r.owner || ''}`.toLowerCase().includes(f)) : all;
            const btn = (r) => {
                const n = r.slug === cur ? 0 : chatApi.unreadFor(r.slug);
                const active = r.slug === cur;
                return `<button type="button" class="chat-room${active ? ' active' : ''}" role="tab" aria-selected="${active}" data-room="${escapeHtml(r.slug)}" title="${escapeHtml(r.description || '')}">` +
                    `<i class="ti ${escapeHtml(r.icon || 'ti-hash')}"></i><span class="cr-name">${escapeHtml(r.title)}</span>` +
                    (r.read_only ? '<i class="ti ti-lock cr-lock"></i>' : '') +
                    (n > 0 ? `<span class="cr-dot">${n > 9 ? '9+' : n}</span>` : '') + `</button>`;
            };
            // Групи можна згортати, щоб при багатьох кімнатах не плутатися. Під час пошуку показуємо все знайдене.
            const groups = [
                { key: 'sys', title: 'Кімнати', rooms: list.filter(r => !r.dm && !r.user_room) },
                { key: 'usr', title: 'Кімнати спільноти', rooms: list.filter(r => !r.dm && r.user_room) },
                { key: 'dm', title: 'Особисті', rooms: list.filter(r => r.dm) },
            ];
            const showHint = !f && !groups[2].rooms.length;
            let html = '';
            for (const g of groups) {
                if (!g.rooms.length && !(g.key === 'dm' && showHint)) continue;
                const folded = !f && !!folds[g.key];
                const unread = g.rooms.reduce((s, r) => s + (r.slug === cur ? 0 : chatApi.unreadFor(r.slug)), 0);
                html += `<button type="button" class="chat-rooms-sep" data-fold="${g.key}" aria-expanded="${!folded}"><i class="ti ti-chevron-down fold-ic"></i><span>${g.title}</span>` +
                    (folded && unread > 0 ? `<span class="cr-dot">${unread > 9 ? '9+' : unread}</span>` : '') +
                    (g.rooms.length ? `<span class="fold-n">${g.rooms.length}</span>` : '') + '</button>';
                if (folded) continue;
                if (g.rooms.length) html += g.rooms.map(btn).join('');
                else html += (appState.isLoggedIn
                    ? '<div class="chat-rooms-hint">Особисті розмови доступні між друзями.</div><a class="chat-room" href="friends.html"><i class="ti ti-user-plus"></i><span class="cr-name">Додати друзів за кодом</span></a>'
                    : '<div class="chat-rooms-hint">Увійдіть, щоб спілкуватися особисто з друзями.</div>');
            }
            if (!list.length) html = '<div class="chat-rooms-hint">Нічого не знайдено.</div>';
            const top = this.roomsEl.scrollTop;
            this.listEl.innerHTML = html;
            this.roomsEl.scrollTop = top;
        }

        render() {
            this.renderRooms();
            const room = chatApi.getRoom();
            this.titleEl.textContent = room ? room.title : 'Чат';
            this.titleEl.title = room ? (room.description || '') : '';
            this.manageBtn.hidden = !(room && room.user_room);
            const oc = this.root.querySelector('.online-count');
            if (oc) oc.classList.toggle('dm-hidden', !!(room && room.dm));   // «активних за добу» не має сенсу в розмові двох
            const canWrite = chatApi.canWrite() || !room;
            this.inputAreaEl.style.display = canWrite ? '' : 'none';
            this.readonlyEl.classList.toggle('show', !canWrite);
            if (this.roomSlug !== chatApi.getRoomSlug()) {      // перемкнули кімнату: починаємо з низу нової стрічки
                this.roomSlug = chatApi.getRoomSlug();
                this.firstRender = true;
                this.lastCount = 0;
                this.hideNewBtn();
            }
            if (!chatApi.isLoaded()) {
                const err = chatApi.getError();
                this.list.innerHTML = `<div class="chat-empty">${err ? escapeHtml(err) + '<br>Повторюємо спробу...' : 'Завантаження чату...'}</div>`;
                this.countEl.textContent = '0';
                return;
            }
            const msgs = chatApi.getMessages();
            const me = currentUser();
            const wasNearBottom = this.firstRender || this.nearBottom();

            let html = '';
            let prev = null;
            msgs.forEach(m => {
                const sameDay = prev && dayKey(prev.timestamp) === dayKey(m.timestamp);
                if (!sameDay) html += `<div class="chat-day"><span>${escapeHtml(dayLabel(m.timestamp))}</span></div>`;
                const grouped = sameDay && prev.author === m.author && m.timestamp - prev.timestamp < GROUP_GAP_MS;
                const mine = me && m.author === me;
                html += `<div class="msg-wrap${mine ? ' me' : ''}${grouped ? ' grouped' : ''}">` +
                    (grouped ? '' : `<div class="msg-author"${mine ? ' style="text-align:right;"' : ''}>${mine ? 'Ви' : escapeHtml(m.author)} · ${formatTime(m.timestamp)}</div>`) +
                    `<div class="msg-bubble">${escapeHtml(m.text)}</div>` +
                    (!m.dm && !mine ? reportBtn('chat', m.id, m.author) : '') +
                    (isStaff() && !m.dm ? `<button type="button" class="msg-del" data-del="${m.id}" title="Видалити (модератор)" aria-label="Видалити повідомлення">✕</button>` : '') +
                    `</div>`;
                prev = m;
            });
            if (!msgs.length) html = '<div class="chat-empty">У цій кімнаті ще тихо. Напишіть першим!</div>';
            this.list.innerHTML = html;

            // Лічильник активних за добу
            const now = Date.now();
            this.countEl.textContent = new Set(msgs.filter(m => now - m.timestamp < DAY_MS).map(m => m.author)).size;

            // Прокрутка: до низу, якщо ми були внизу; інакше показуємо кнопку "нові"
            const added = msgs.length - this.lastCount;
            if (wasNearBottom || this.forceStick) {
                this.scrollToBottom();
            } else if (added > 0) {
                this.pending += added;
                this.newBtn.textContent = `↓ Нові повідомлення (${this.pending})`;
                this.newBtn.style.display = 'block';
            }
            this.forceStick = false;
            this.firstRender = false;
            this.lastCount = msgs.length;
        }

        focusInput() {
            this.input.focus();
        }
    }

    // ====================== МОНТУВАННЯ ======================
    function init() {
        injectStyles();

        const dock = document.getElementById('chatDock');
        let dockView = null;
        if (dock) {
            document.body.classList.add('has-chat-dock');
            dock.classList.add('chat-dock');
            dockView = new ChatView(dock, { closable: false, onExpand: () => openBig() });
        }

        // Плаваюча кнопка + панель (на головній видима лише на телефоні)
        const overlay = document.createElement('div');
        overlay.className = 'chat-sheet-overlay';
        const panel = document.createElement('div');
        panel.className = 'chat-float';
        panel.setAttribute('role', 'dialog');
        panel.setAttribute('aria-label', 'Чат');
        const fab = document.createElement('button');
        fab.type = 'button';
        fab.className = 'chat-fab chat-fab-live';
        fab.setAttribute('aria-label', 'Відкрити чат');
        fab.innerHTML = '<i class="ti ti-messages"></i><span class="chat-fab-badge" style="display:none;">0</span>';
        document.body.appendChild(overlay);
        document.body.appendChild(panel);
        document.body.appendChild(fab);

        // Іконка в шапці (якщо шапки немає — лишається плаваюча кнопка)
        const headerActions = document.querySelector('.header-actions');
        const mode = (CHAT_ICON_MODE === 'fab' || !headerActions) ? 'fab' : CHAT_ICON_MODE;
        document.body.classList.add('chat-icon-' + mode);
        let headerBtn = null;
        if (mode !== 'fab') {
            headerBtn = document.createElement('button');
            headerBtn.type = 'button';
            headerBtn.className = 'btn-ghost chat-header-btn';
            headerBtn.setAttribute('aria-label', 'Чат');
            headerBtn.innerHTML = '<i class="ti ti-messages"></i><span class="chat-header-badge" style="display:none;">0</span>';
            headerActions.insertBefore(headerBtn, headerActions.firstChild);
        }

        let isOpen = false;
        const badge = fab.querySelector('.chat-fab-badge');
        const headerBadge = headerBtn ? headerBtn.querySelector('.chat-header-badge') : null;

        function setBadge(text) {
            [badge, headerBadge].forEach(b => {
                if (!b) return;
                b.textContent = text;
                b.style.display = text ? 'flex' : 'none';
            });
        }

        function dockVisible() {
            return !!dockView && window.innerWidth > MOBILE_MAX && !document.hidden;
        }

        function updateBadge() {
            if (isOpen || bigOpen) {
                setBadge('');
                return;
            }
            // непрочитані в поточній кімнаті (з кешу) плюс у всіх інших (з сервера)
            const unread = chatApi.unreadFor(chatApi.getRoomSlug()) + chatApi.unreadElsewhere();
            setBadge(unread > 9 ? '9+' : (unread > 0 ? String(unread) : ''));
        }

        const floatView = new ChatView(panel, {
            closable: true,
            onClose: () => close(),
            onExpand: () => openBig()
        });

        // Розгорнутий чат — окреме вікно по центру (лише ПК), той самий ChatView
        let bigOpen = false;
        const bigBackdrop = document.createElement('div');
        bigBackdrop.className = 'chat-expanded-backdrop';
        const big = document.createElement('div');
        big.className = 'chat-expanded';
        big.setAttribute('role', 'dialog');
        big.setAttribute('aria-label', 'Чат');
        document.body.appendChild(bigBackdrop);
        document.body.appendChild(big);
        const bigView = new ChatView(big, { closable: true, onClose: () => closeBig() });

        function openBig() {
            if (window.innerWidth <= MOBILE_MAX) return;
            if (isOpen) close();
            bigOpen = true;
            big.classList.add('open');
            bigBackdrop.classList.add('show');
            chatApi.markSeen();
            updateBadge();
            bigView.scrollToBottom();
            bigView.focusInput();
        }

        function closeBig() {
            bigOpen = false;
            big.classList.remove('open');
            bigBackdrop.classList.remove('show');
            updateBadge();
        }
        bigBackdrop.addEventListener('click', closeBig);

        function open() {
            isOpen = true;
            panel.classList.add('open');
            overlay.classList.add('show');
            chatApi.markSeen();
            updateBadge();
            floatView.scrollToBottom();
            if (window.innerWidth > MOBILE_MAX) floatView.focusInput();
        }

        function close() {
            isOpen = false;
            panel.classList.remove('open');
            overlay.classList.remove('show');
            updateBadge();
        }

        const toggle = () => (isOpen ? close() : open());
        fab.addEventListener('click', toggle);
        if (headerBtn) headerBtn.addEventListener('click', toggle);
        overlay.addEventListener('click', close);
        // На десктопі клік повз панель закриває її
        document.addEventListener('mousedown', (e) => {
            if (!isOpen || window.innerWidth <= MOBILE_MAX) return;
            if (panel.contains(e.target) || e.target.closest('.chat-fab-live, .chat-header-btn, .modal, .chat-modal-ov')) return;
            close();
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && bigOpen) closeBig();
            else if (e.key === 'Escape' && isOpen) close();
        });

        // Відкрити особисту розмову з друга (кнопка «Написати» на сторінці друзів)
        window.autospilnotaChat = {
            openDm(name) {
                chatApi.openDm(name);
                if (window.innerWidth > MOBILE_MAX) openBig(); else if (!isOpen) open();
                chatApi.markSeen();
            }
        };

        chatApi.subscribe(() => {
            if (isOpen || bigOpen || dockVisible()) chatApi.markSeen();
            updateBadge();
        });
        document.addEventListener('visibilitychange', () => {
            if (dockVisible()) chatApi.markSeen();
            updateBadge();
        });

        // Запуск опитування сервера
        pollOnce();
        schedulePoll();
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) pollOnce();
            schedulePoll();
        });
        // Після входу чи виходу «свої» повідомлення мають змінити вигляд
        document.addEventListener('autospilnota:auth', () => notify());

        if (dockVisible()) chatApi.markSeen();
        updateBadge();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
