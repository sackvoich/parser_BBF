// BBF Analytics Client — Vanilla JS SPA
// Исправлено: escapeHtml везде, проверка !res.ok, линейная ось X графиков,
// фильтры календаря/PBP, селектор сезонов команды, Enter в формах, AbortController.

const state = {
  activeTab: 'home',
  autoRefresh: false,
  autoRefreshTimer: null,
  progressionChart: null,
  leadChart: null,
  matchAbort: null,       // AbortController для гонки при быстрых кликах
  calendarMatches: [],    // сырые матчи календаря (для фильтров)
  pbpRows: [],            // сырые события PBP (для фильтров)
  teamSeasons: [],        // сезоны выбранной команды
  currentTeamId: null,
};

// ==========================================
// УТИЛИТЫ
// ==========================================
function escapeHtml(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

async function fetchJson(url, options = {}) {
  const res = await fetch(url, options);
  let data = null;
  try { data = await res.json(); } catch (_) { /* не-JSON ответ */ }
  if (!res.ok) {
    const detail = data && data.detail ? data.detail : `HTTP ${res.status}`;
    const err = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
    err.status = res.status;
    throw err;
  }
  return data;
}

function errorCard(message) {
  return `<div class="card" style="border-color: var(--accent-red);">
    <p style="color: var(--accent-red);">⚠️ ${escapeHtml(message)}</p>
  </div>`;
}

function loadingBlock(text) {
  return `<div class="loading-overlay"><div class="spinner"></div><p>${escapeHtml(text)}</p></div>`;
}

// ==========================================
// ИНИЦИАЛИЗАЦИЯ
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
  initTabs();
  initAutoRefresh();
  initForms();
  loadActiveComps();
});

function initTabs() {
  document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', () => switchTab(tab.dataset.tab));
  });
}

function initForms() {
  // Enter в полях ввода = нажатие кнопки (submit форм)
  const bind = (formId, handler) => {
    const form = document.getElementById(formId);
    if (form) form.addEventListener('submit', (e) => { e.preventDefault(); handler(); });
  };
  bind('form-calendar', loadCalendar);
  bind('form-match', () => {
    const gid = document.getElementById('match-game-id').value.trim();
    if (gid) loadMatchDetails(gid);
  });
  bind('form-team', () => {
    const tid = document.getElementById('team-id-input').value.trim();
    if (tid) loadTeamSeasonsAndParse(tid);
  });
  bind('form-tournament', loadTournamentStages);

  document.getElementById('btn-home-refresh')?.addEventListener('click', () => loadActiveComps(true));
  document.getElementById('btn-tour-calculate')?.addEventListener('click', calculateTournament);
  document.getElementById('team-season-select')?.addEventListener('change', () => {
    if (state.currentTeamId) loadTeamDetails(state.currentTeamId);
  });
  document.getElementById('pbp-markers-toggle')?.addEventListener('change', () => {
    const gid = document.getElementById('match-game-id').value.trim();
    if (gid) loadMatchDetails(gid);
  });
}

function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll('.nav-tab').forEach(t => {
    t.classList.toggle('active', t.dataset.tab === tabName);
  });
  document.querySelectorAll('.tab-pane').forEach(p => {
    p.classList.toggle('active', p.id === `tab-${tabName}`);
  });
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function navigateToMatch(gameId) {
  const input = document.getElementById('match-game-id');
  if (input) input.value = gameId;
  switchTab('match');
  loadMatchDetails(gameId);
}

function navigateToCalendar(compId) {
  const input = document.getElementById('cal-comp-id');
  if (input) input.value = compId;
  switchTab('calendar');
  loadCalendar();
}

function navigateToTournament(compId) {
  const input = document.getElementById('tour-root-id');
  if (input) input.value = compId;
  switchTab('tournament');
  loadTournamentStages();
}

// ==========================================
// 1. ГЛАВНАЯ: АКТИВНЫЕ ТУРНИРЫ
// ==========================================
async function loadActiveComps(force = false) {
  const container = document.getElementById('active-comps-list');
  const dBack = document.getElementById('home-days-back')?.value || 7;
  const dFwd = document.getElementById('home-days-fwd')?.value || 7;

  container.innerHTML = loadingBlock('Сканирование активных турниров БФБ...');

  try {
    const data = await fetchJson(`/api/comps/active?days_back=${dBack}&days_forward=${dFwd}&force_refresh=${force}`);
    renderActiveComps(data.competitions || []);
  } catch (err) {
    container.innerHTML = errorCard(`Ошибка при загрузке турниров: ${err.message}`);
  }
}

function renderActiveComps(comps) {
  const container = document.getElementById('active-comps-list');
  if (!comps || comps.length === 0) {
    container.innerHTML = `<div class="card"><p style="color: var(--text-muted);">Активных турниров в выбранном окне не найдено. Расширьте диапазон дней.</p></div>`;
    return;
  }

  container.innerHTML = comps.map((comp, idx) => {
    const hasLive = (comp.games || []).some(g => g.GameStatus === 2);
    const cardClass = hasLive ? 'comp-card live-glow' : 'comp-card';
    const liveBadge = hasLive ? '<span class="badge-live-pulse"><span class="pulse-dot"></span> LIVE ИДЁТ</span>' : '';
    const games = comp.games || [];

    return `
      <div class="card ${cardClass}">
        <div class="card-header-bar">
          <div>
            <h3 style="font-size: 1.25rem; font-weight: 800; display:flex; align-items:center; gap:0.5rem; flex-wrap:wrap;">
              🏆 ${escapeHtml(comp.name)} · <span style="color: var(--accent-orange); font-size: 1rem;">${escapeHtml(comp.section)}</span> ${liveBadge}
            </h3>
            <p style="font-size: 0.8rem; color: var(--text-dim); margin-top: 0.2rem;">
              ID турнира: <code>${escapeHtml(comp.comp_id)}</code> · Матчей в периоде: <b>${escapeHtml(comp.games_count)}</b>
            </p>
          </div>
          <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
            <button class="btn btn-secondary btn-sm" data-action="calendar" data-comp="${escapeHtml(comp.comp_id)}">📅 Календарь</button>
            <button class="btn btn-secondary btn-sm" data-action="tournament" data-comp="${escapeHtml(comp.comp_id)}">📊 Таблица</button>
          </div>
        </div>

        <p style="font-size: 0.78rem; text-transform: uppercase; font-weight: 700; color: var(--text-dim); margin-top: 0.8rem;">
          ⚡ Быстрый переход к матчам:
        </p>
        <div class="quick-match-grid">
          ${games.slice(0, 6).map(renderQuickMatchCard).join('')}
        </div>

        ${games.length > 6 ? `
          <details style="margin-top: 0.85rem;">
            <summary style="cursor:pointer; color: var(--text-muted); font-size: 0.85rem; font-weight: 600;">
              📋 Все матчи турнира (${games.length})
            </summary>
            <div class="table-responsive" style="margin-top: 0.6rem; max-height: 380px;">
              ${renderGenericTable(games.map(g => ({
                'ID': g.GameID,
                'Дата': g.GameDate,
                'Время': g.GameTimeMsk || g.GameTime || '',
                'Хозяева': (g.ShortTeamNameAru || '').trim(),
                'Гости': (g.ShortTeamNameBru || '').trim(),
                'Счёт': (g.GameStatus === 1 || g.GameStatus === 2) ? `${g.ScoreA}:${g.ScoreB}` : (g.GameTimeMsk || '—'),
                'Этап': g.CompNameRu || '',
                'Статус': g.GameStatus === 2 ? '🔴 LIVE' : (g.GameStatus === 1 ? '✅ Завершён' : '⏳ Ожидается'),
              })))}
            </div>
          </details>
        ` : ''}
      </div>
    `;
  }).join('');

  // Делегированные обработчики (без инлайн onclick с подстановкой данных)
  container.querySelectorAll('[data-action="calendar"]').forEach(btn =>
    btn.addEventListener('click', () => navigateToCalendar(btn.dataset.comp)));
  container.querySelectorAll('[data-action="tournament"]').forEach(btn =>
    btn.addEventListener('click', () => navigateToTournament(btn.dataset.comp)));
  container.querySelectorAll('[data-game]').forEach(card =>
    card.addEventListener('click', () => navigateToMatch(card.dataset.game)));
}

function renderQuickMatchCard(g) {
  const isLive = g.GameStatus === 2;
  const isDone = g.GameStatus === 1;
  const cardClass = isLive ? 'match-btn-card live-card' : 'match-btn-card';

  let icon = '⏳';
  let scoreText = g.GameTimeMsk || g.GameTime || '--:--';
  if (isLive) { icon = '🔴'; scoreText = `${g.ScoreA || 0}:${g.ScoreB || 0} LIVE`; }
  else if (isDone) { icon = '✅'; scoreText = `${g.ScoreA || 0}:${g.ScoreB || 0}`; }

  const teamA = (g.ShortTeamNameAru || g.TeamNameAru || 'Команда 1').trim();
  const teamB = (g.ShortTeamNameBru || g.TeamNameBru || 'Команда 2').trim();

  return `
    <div class="${cardClass}" data-game="${escapeHtml(g.GameID)}" role="button" tabindex="0"
         title="${escapeHtml(g.GameDate || '')} · ${escapeHtml(g.CompNameRu || '')} · ID: ${escapeHtml(g.GameID)}">
      <div class="match-card-teams">
        <span>${escapeHtml(teamA)}</span>
        <span class="match-card-score">${escapeHtml(scoreText)}</span>
      </div>
      <div class="match-card-teams" style="color: var(--text-muted);">
        <span>${escapeHtml(teamB)}</span>
      </div>
      <div class="match-card-meta">
        <span>${icon} ${escapeHtml(g.GameDate || '')}</span>
        <span>ID: ${escapeHtml(g.GameID)}</span>
      </div>
    </div>
  `;
}

// Автообновление LIVE
function initAutoRefresh() {
  const toggle = document.getElementById('auto-refresh-toggle');
  toggle?.addEventListener('change', (e) => {
    state.autoRefresh = e.target.checked;
    if (state.autoRefresh) startAutoRefresh();
    else stopAutoRefresh();
  });
}

function startAutoRefresh() {
  stopAutoRefresh();
  state.autoRefreshTimer = setInterval(async () => {
    if (state.activeTab !== 'home') return;
    try {
      const dBack = document.getElementById('home-days-back')?.value || 7;
      const dFwd = document.getElementById('home-days-fwd')?.value || 7;
      const data = await fetchJson(`/api/comps/refresh-live?days_back=${dBack}&days_forward=${dFwd}`);
      if (data.competitions && state.activeTab === 'home') {
        renderActiveComps(data.competitions);
      }
    } catch (err) {
      console.warn('Auto refresh error:', err);
    }
  }, 30000);
}

function stopAutoRefresh() {
  if (state.autoRefreshTimer) {
    clearInterval(state.autoRefreshTimer);
    state.autoRefreshTimer = null;
  }
}

// ==========================================
// 2. КАЛЕНДАРЬ (с фильтром по статусу)
// ==========================================
async function loadCalendar() {
  const compId = document.getElementById('cal-comp-id').value.trim();
  if (!compId) { alert('Пожалуйста, введите ID турнира'); return; }

  const container = document.getElementById('calendar-results');
  const dBack = document.getElementById('cal-days-back').value || 14;
  const dFwd = document.getElementById('cal-days-fwd').value || 14;

  container.innerHTML = loadingBlock('Загрузка календаря матчей...');

  try {
    const data = await fetchJson(`/api/calendar?comp_id=${encodeURIComponent(compId)}&days_back=${dBack}&days_forward=${dFwd}`);
    state.calendarMatches = data.matches || [];
    renderCalendarTable();
  } catch (err) {
    container.innerHTML = errorCard(`Ошибка календаря: ${err.message}`);
  }
}

function renderCalendarTable() {
  const container = document.getElementById('calendar-results');
  const matches = state.calendarMatches;
  if (!matches.length) {
    container.innerHTML = `<div class="card"><p style="color:var(--text-muted)">Матчи не найдены для указанного турнира.</p></div>`;
    return;
  }

  const activeFilters = Array.from(document.querySelectorAll('.cal-status-filter:checked')).map(c => c.value);
  const filtered = activeFilters.length ? matches.filter(m => activeFilters.includes(m.status)) : matches;

  const rows = filtered.map(m => {
    let statusBadge = `<span style="color:var(--text-dim)">⏳ ${escapeHtml(m.status)}</span>`;
    if (m.status === 'LIVE') statusBadge = `<span style="color:var(--accent-red); font-weight:bold;">🔴 LIVE</span>`;
    if (m.status === 'ЗАВЕРШЕН') statusBadge = `<span style="color:var(--accent-green)">✅ ЗАВЕРШЕН</span>`;

    return `
      <tr>
        <td><b>${escapeHtml(m.id)}</b></td>
        <td>${escapeHtml(m.date)} <small style="color:var(--text-dim)">(${escapeHtml(m.day)})</small></td>
        <td><b>${escapeHtml(m.team_a)}</b></td>
        <td style="color:var(--accent-orange); font-weight:800; font-size:1rem;">${escapeHtml(m.score)}</td>
        <td><b>${escapeHtml(m.team_b)}</b></td>
        <td>${statusBadge}</td>
        <td><small style="color:var(--text-muted)">${escapeHtml(m.tournament)}</small></td>
        <td><button class="btn btn-primary btn-sm" data-game="${escapeHtml(m.id)}">🏀 Парсить</button></td>
      </tr>
    `;
  }).join('');

  container.innerHTML = `
    <div class="card">
      <div class="card-header-bar">
        <h4>Найдено матчей: ${filtered.length} из ${matches.length}</h4>
        <div style="display:flex; gap:1rem; flex-wrap:wrap;">
          <label class="toggle-container"><input type="checkbox" class="cal-status-filter" value="ЗАВЕРШЕН" ${activeFilters.includes('ЗАВЕРШЕН') || !activeFilters.length ? 'checked' : ''}> ✅ Завершённые</label>
          <label class="toggle-container"><input type="checkbox" class="cal-status-filter" value="LIVE" ${activeFilters.includes('LIVE') || !activeFilters.length ? 'checked' : ''}> 🔴 LIVE</label>
          <label class="toggle-container"><input type="checkbox" class="cal-status-filter" value="ЗАПЛАНИРОВАН" ${activeFilters.includes('ЗАПЛАНИРОВАН') || !activeFilters.length ? 'checked' : ''}> ⏳ Ожидаются</label>
        </div>
      </div>
      <div class="table-responsive">
        <table class="custom-table">
          <thead>
            <tr><th>ID</th><th>Дата</th><th>Хозяева</th><th>Счёт / Время</th><th>Гости</th><th>Статус</th><th>Турнир</th><th>Действие</th></tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>
  `;

  container.querySelectorAll('.cal-status-filter').forEach(cb =>
    cb.addEventListener('change', renderCalendarTable));
  container.querySelectorAll('[data-game]').forEach(btn =>
    btn.addEventListener('click', () => navigateToMatch(btn.dataset.game)));
}

// ==========================================
// 3. МАТЧ: ЕДИНЫЙ БАНДЛ + ФИЛЬТРЫ PBP
// ==========================================
async function loadMatchDetails(gameId) {
  const container = document.getElementById('match-details-container');

  // Отменяем предыдущий запрос, если пользователь быстро кликнул другой матч
  if (state.matchAbort) state.matchAbort.abort();
  const controller = new AbortController();
  state.matchAbort = controller;

  container.innerHTML = loadingBlock(`Сбор полной статистики матча ${gameId}...`);
  const markers = document.getElementById('pbp-markers-toggle')?.checked ? 'true' : 'false';

  try {
    const data = await fetchJson(`/api/match/${encodeURIComponent(gameId)}/full?include_markers=${markers}`, { signal: controller.signal });
    if (state.matchAbort !== controller) return; // устаревший ответ — игнорируем
    state.pbpRows = (data.pbp && data.pbp.rows) || [];
    renderMatchView(gameId, data);
    renderMatchCharts(data.charts);
    renderPbpTable();
  } catch (err) {
    if (err.name === 'AbortError') return;
    if (state.matchAbort !== controller) return;
    if (err.status === 425) {
      // Протокол ещё не выгружен федерацией — даём понятное состояние и повтор
      container.innerHTML = `
        <div class="card" style="border-color: var(--accent-amber); text-align:center; padding:2rem;">
          <h3 style="margin-bottom:0.5rem;">⏳ Протокол ещё не выгружен</h3>
          <p style="color:var(--text-muted); margin-bottom:1rem;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" id="btn-match-retry">🔄 Обновить</button>
        </div>`;
      document.getElementById('btn-match-retry')?.addEventListener('click', () => loadMatchDetails(gameId));
      return;
    }
    container.innerHTML = errorCard(`Ошибка при обработке матча: ${err.message}`);
  }
}

function renderMatchView(gameId, data) {
  const container = document.getElementById('match-details-container');
  const sum = data.summary || {};
  const fouls = data.fouls || { rows: [], total: 0, personal: 0 };
  const pbp = data.pbp || { rows: [], total: 0, scored_count: 0 };
  const gid = escapeHtml(gameId);

  container.innerHTML = `
    <div class="match-scoreboard">
      <div class="scoreboard-meta">${escapeHtml(sum.tournament || 'Баскетбол Беларусь')} · ${escapeHtml(sum.datetime || '')}</div>
      <div class="scoreboard-teams-row">
        <div class="team-block"><div class="team-block-name">${escapeHtml(sum.team_a || 'Команда 1')}</div></div>
        <div class="score-center-block">
          <div class="final-score">${escapeHtml(sum.score_final || '0:0')}</div>
          <div class="periods-breakdown">Периоды: ${escapeHtml(sum.score_periods || '—')}</div>
        </div>
        <div class="team-block"><div class="team-block-name">${escapeHtml(sum.team_b || 'Команда 2')}</div></div>
      </div>
      <div class="scoreboard-details">
        <span>📍 ${escapeHtml(sum.location || 'Не указано')}</span>
        <span>👥 Зрители: ${escapeHtml(sum.spectators || '—')}</span>
        <span>⚖️ Судьи: ${escapeHtml(sum.referees || '—')}</span>
        <span>📋 Комиссар: ${escapeHtml(sum.commissioner || '—')}</span>
      </div>
    </div>

    <div class="card">
      <div class="card-header-bar">
        <h4>📥 Экспорт протоколов матча в CSV:</h4>
        <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
          <a class="btn btn-secondary btn-sm" href="/api/match/${gid}/download/players">Игроки (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gid}/download/teams">Команды (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gid}/download/info">Инфо о матче (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gid}/download/pbp">Play-by-play (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gid}/download/fouls">Фолы (.csv)</a>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin-bottom:0.5rem;">📈 Графики динамики матча</h3>
      <div class="charts-grid">
        <div>
          <h5 style="color:var(--text-muted); margin-bottom:0.5rem;">Прогрессия счёта во времени</h5>
          <div class="chart-container"><canvas id="chart-progression"></canvas></div>
        </div>
        <div>
          <h5 style="color:var(--text-muted); margin-bottom:0.5rem;">Lead Tracker (разница очков)</h5>
          <div class="chart-container"><canvas id="chart-lead"></canvas></div>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin-bottom:1rem;">🏀 Статистика игроков</h3>
      <div class="table-responsive">${renderGenericTable(data.players || [])}</div>
    </div>

    <div class="card">
      <h3 style="margin-bottom:1rem;">🏢 Суммарная статистика команд</h3>
      <div class="table-responsive">${renderGenericTable(data.teams || [])}</div>
    </div>

    <div class="card">
      <div class="card-header-bar">
        <h3>📝 Play-by-Play протокол</h3>
      </div>
      <div class="metric-row">
        <div class="metric-pill"><span class="metric-pill-label">Событий всего</span><span class="metric-pill-value">${escapeHtml(pbp.total)}</span></div>
        <div class="metric-pill"><span class="metric-pill-label">Результативных бросков</span><span class="metric-pill-value">${escapeHtml(pbp.scored_count)}</span></div>
      </div>
      <div style="display:flex; gap:0.75rem; flex-wrap:wrap; margin-bottom:0.75rem;">
        <select id="pbp-period-filter" class="form-control"><option value="">Все периоды</option></select>
        <select id="pbp-event-filter" class="form-control"><option value="">Все типы событий</option></select>
      </div>
      <div id="pbp-table-holder" class="table-responsive" style="max-height: 480px;"></div>
    </div>

    <div class="card">
      <h3 style="margin-bottom:1rem;">🟨 Фолы матча</h3>
      <div class="metric-row">
        <div class="metric-pill"><span class="metric-pill-label">Всего фолов</span><span class="metric-pill-value">${escapeHtml(fouls.total)}</span></div>
        <div class="metric-pill"><span class="metric-pill-label">Личных фолов</span><span class="metric-pill-value">${escapeHtml(fouls.personal)}</span></div>
      </div>
      <div class="table-responsive" style="max-height: 400px;">${renderGenericTable(fouls.rows || [])}</div>
    </div>
  `;

  // Заполняем фильтры PBP уникальными значениями
  const periods = [...new Set(state.pbpRows.map(r => r['Период']).filter(Boolean))];
  const events = [...new Set(state.pbpRows.map(r => r['Событие']).filter(Boolean))];
  const periodSel = document.getElementById('pbp-period-filter');
  const eventSel = document.getElementById('pbp-event-filter');
  periods.forEach(p => periodSel.insertAdjacentHTML('beforeend', `<option value="${escapeHtml(p)}">${escapeHtml(p)}</option>`));
  events.forEach(ev => eventSel.insertAdjacentHTML('beforeend', `<option value="${escapeHtml(ev)}">${escapeHtml(ev)}</option>`));
  periodSel.addEventListener('change', renderPbpTable);
  eventSel.addEventListener('change', renderPbpTable);
}

function renderPbpTable() {
  const holder = document.getElementById('pbp-table-holder');
  if (!holder) return;
  const period = document.getElementById('pbp-period-filter')?.value || '';
  const event = document.getElementById('pbp-event-filter')?.value || '';
  let rows = state.pbpRows;
  if (period) rows = rows.filter(r => r['Период'] === period);
  if (event) rows = rows.filter(r => r['Событие'] === event);
  holder.innerHTML = renderGenericTable(rows);
}

// Графики: ЛИНЕЙНАЯ ось X (реальное время), двухцветный Lead Tracker
function renderMatchCharts(data) {
  if (!data || !data.time_points || data.time_points.length < 2) return;

  const ctxProg = document.getElementById('chart-progression');
  const ctxLead = document.getElementById('chart-lead');
  if (!ctxProg || !ctxLead) return;

  if (state.progressionChart) state.progressionChart.destroy();
  if (state.leadChart) state.leadChart.destroy();

  const points = (arr) => data.time_points.map((t, i) => ({ x: Number(t), y: arr[i] }));
  const maxTime = Math.max(...data.time_points.map(Number));

  const xScale = {
    type: 'linear',
    min: 0,
    max: Math.ceil(maxTime / 5) * 5,
    title: { display: true, text: 'Минуты матча', color: '#64748b' },
    grid: { color: 'rgba(255,255,255,0.05)' },
    ticks: { stepSize: 5, callback: (v) => `${v}'` },
  };

  state.progressionChart = new Chart(ctxProg, {
    type: 'line',
    data: {
      datasets: [
        { label: data.team1, data: points(data.score_a), borderColor: '#0ea5e9', backgroundColor: 'transparent', stepped: true, borderWidth: 2.5, pointRadius: 0 },
        { label: data.team2, data: points(data.score_b), borderColor: '#ff5722', backgroundColor: 'transparent', stepped: true, borderWidth: 2.5, pointRadius: 0 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      parsing: false,
      scales: {
        x: xScale,
        y: { title: { display: true, text: 'Очки', color: '#64748b' }, grid: { color: 'rgba(255,255,255,0.05)' } },
      },
      plugins: {
        legend: { labels: { color: '#f8fafc' } },
        tooltip: { callbacks: { title: (items) => `${Number(items[0].parsed.x).toFixed(1)}-я минута` } },
      },
    },
  });

  state.leadChart = new Chart(ctxLead, {
    type: 'line',
    data: {
      datasets: [{
        label: `Разница (+ ${data.team1} / − ${data.team2})`,
        data: points(data.lead_margin),
        borderColor: '#94a3b8',
        stepped: true,
        borderWidth: 1.5,
        pointRadius: 0,
        fill: {
          target: 'origin',
          above: 'rgba(14, 165, 233, 0.30)',  // лидирует команда 1 — синий
          below: 'rgba(255, 87, 34, 0.30)',   // лидирует команда 2 — оранжевый
        },
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      parsing: false,
      scales: {
        x: xScale,
        y: { title: { display: true, text: 'Разница очков', color: '#64748b' }, grid: { color: 'rgba(255,255,255,0.05)' } },
      },
      plugins: {
        legend: { labels: { color: '#f8fafc' } },
        tooltip: { callbacks: { title: (items) => `${Number(items[0].parsed.x).toFixed(1)}-я минута` } },
      },
    },
  });
}

// ==========================================
// 4. КОМАНДА: СЕЛЕКТОР СЕЗОНОВ + ПАРСИНГ
// ==========================================
async function loadTeamSeasonsAndParse(teamId) {
  state.currentTeamId = teamId;
  const seasonSel = document.getElementById('team-season-select');
  seasonSel.innerHTML = '<option value="">Последний доступный</option>';

  try {
    const data = await fetchJson(`/api/team/${encodeURIComponent(teamId)}/seasons`);
    state.teamSeasons = data.seasons || [];
    state.teamSeasons.forEach(s => {
      seasonSel.insertAdjacentHTML('beforeend',
        `<option value="${escapeHtml(s.CompID)}">${escapeHtml(s.SeasonName)} (ID: ${escapeHtml(s.CompID)})</option>`);
    });
    document.getElementById('team-season-block').style.display = 'block';
  } catch (err) {
    // Сезоны не загрузились — не страшно, парсим последний
    document.getElementById('team-season-block').style.display = 'none';
  }

  loadTeamDetails(teamId);
}

async function loadTeamDetails(teamId) {
  const container = document.getElementById('team-results-container');
  const minGames = document.getElementById('team-min-games').value || 5;
  const seasonId = document.getElementById('team-season-select')?.value || '';

  container.innerHTML = loadingBlock(`Парсинг данных команды ${teamId}...`);

  try {
    let url = `/api/team/${encodeURIComponent(teamId)}/parse?min_games=${minGames}`;
    if (seasonId) url += `&season_id=${encodeURIComponent(seasonId)}`;
    const data = await fetchJson(url);
    renderTeamView(data, seasonId);
  } catch (err) {
    container.innerHTML = errorCard(`Ошибка: ${err.message}`);
  }
}

function renderTeamView(data, seasonId) {
  const container = document.getElementById('team-results-container');
  const tid = escapeHtml(data.team_id);
  const seasonQs = seasonId ? `?season_id=${encodeURIComponent(seasonId)}` : '';
  const statsUrl = `/api/team/${tid}/download/stats${seasonQs}`;
  const statsPrevUrl = `/api/team/${tid}/download/stats${seasonQs ? seasonQs + '&' : '?'}prev=true`;

  let prevSeasonHtml = '';
  if (data.has_previous) {
    prevSeasonHtml = `
      <div class="card" style="border-left: 4px solid var(--accent-blue);">
        <div class="card-header-bar">
          <div>
            <h3>📈 Статистика за прошлый сезон: ${escapeHtml(data.prev_comp_name)} (${escapeHtml(data.prev_season_name)})</h3>
            <p style="font-size:0.8rem; color:var(--text-dim)">Автоматически подтянуто: в выбранном сезоне сыграно мало матчей</p>
          </div>
          <a class="btn btn-secondary btn-sm" href="${statsPrevUrl}">Статистика прошлого сезона (.csv)</a>
        </div>
        <div class="table-responsive">${renderGenericTable(data.stats_prev || [])}</div>
      </div>
    `;
  }

  container.innerHTML = `
    <div class="card" style="border-left: 4px solid var(--accent-orange);">
      <div class="card-header-bar">
        <div>
          <h2 style="font-size: 1.6rem; font-weight: 800;">🏀 ${escapeHtml(data.team_name)}</h2>
          <p style="color: var(--text-muted); font-size: 0.88rem;">
            Сезон: <b>${escapeHtml(data.season_name)}</b> | Турнир: <b>${escapeHtml(data.comp_name)}</b>
          </p>
        </div>
        <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
          <a class="btn btn-secondary btn-sm" href="/api/team/${tid}/download/roster${seasonQs}">Ростер (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/team/${tid}/download/coaches${seasonQs}">Тренеры (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="${statsUrl}">Статистика (.csv)</a>
        </div>
      </div>

      <div class="metric-row">
        <div class="metric-pill"><span class="metric-pill-label">Игроков в ростере</span><span class="metric-pill-value">${escapeHtml(data.counts?.players ?? 0)}</span></div>
        <div class="metric-pill"><span class="metric-pill-label">Тренеры и персонал</span><span class="metric-pill-value">${escapeHtml(data.counts?.coaches ?? 0)}</span></div>
        <div class="metric-pill"><span class="metric-pill-label">Игр в турнире</span><span class="metric-pill-value">${escapeHtml(data.counts?.games ?? 0)}</span></div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin-bottom:1rem;">📋 Состав команды (Ростер)</h3>
      <div class="table-responsive">${renderGenericTable(data.roster || [])}</div>
    </div>

    <div class="card">
      <h3 style="margin-bottom:1rem;">🧑‍🏫 Тренерский штаб и персонал</h3>
      <div class="table-responsive">${renderGenericTable(data.coaches || [])}</div>
    </div>

    <div class="card">
      <h3 style="margin-bottom:1rem;">📈 Статистика игроков (${escapeHtml(data.comp_name)})</h3>
      <div class="table-responsive">
        ${data.stats && data.stats.length > 0 ? renderGenericTable(data.stats) : '<p style="color:var(--text-dim); padding:1rem;">Статистика за выбранный сезон пока отсутствует</p>'}
      </div>
    </div>

    ${prevSeasonHtml}
  `;
}

// ==========================================
// 5. ТУРНИР
// ==========================================
async function loadTournamentStages() {
  const rootId = document.getElementById('tour-root-id').value.trim();
  if (!rootId) { alert('Введите ID сезона или турнира'); return; }

  const container = document.getElementById('tour-stages-list');
  container.innerHTML = '<div class="spinner" style="margin:1rem auto;"></div>';

  try {
    const stages = await fetchJson(`/api/tournament/stages?root_id=${encodeURIComponent(rootId)}`);
    if (!stages || stages.length === 0) {
      container.innerHTML = '<p style="color:var(--text-muted)">Этапы не найдены</p>';
      return;
    }

    container.innerHTML = `
      <div style="display:flex; gap:0.5rem; align-items:center; margin-top:0.75rem;">
        <select id="stage-select-dropdown" class="form-control" style="flex:1;">
          ${stages.map((s, i) => `<option value="${escapeHtml(s.id)}">${i + 1}. ${escapeHtml(s.name)} (ID: ${escapeHtml(s.id)})</option>`).join('')}
        </select>
      </div>
    `;
    document.getElementById('tour-calc-block').style.display = 'block';
  } catch (err) {
    container.innerHTML = errorCard(`Ошибка: ${err.message}`);
  }
}

async function calculateTournament() {
  const dropdown = document.getElementById('stage-select-dropdown');
  if (!dropdown) return;
  const compId = dropdown.value;

  const container = document.getElementById('tournament-results-container');
  container.innerHTML = loadingBlock('Расчёт турнирной таблицы и шахматки...');

  try {
    const data = await fetchJson(`/api/tournament/calculate?comp_id=${encodeURIComponent(compId)}`);
    renderTournamentView(data);
  } catch (err) {
    container.innerHTML = errorCard(`Ошибка: ${err.message}`);
  }
}

function renderTournamentView(data) {
  const container = document.getElementById('tournament-results-container');
  const cid = escapeHtml(data.comp_id);

  let crosstableHtml = '<p style="color:var(--text-dim)">Шахматка пуста</p>';
  if (data.crosstable && data.crosstable.teams && data.crosstable.teams.length > 0) {
    const headerCols = data.crosstable.teams.map(t => `<th>${escapeHtml(t)}</th>`).join('');
    const bodyRows = data.crosstable.rows.map(r => {
      const cells = r.scores.map(s => {
        const cls = s === '---' ? 'crosstable-diag' : '';
        return `<td class="${cls}">${escapeHtml(s).replace(/\n/g, '<br>')}</td>`;
      }).join('');
      return `<tr><th>${escapeHtml(r.team)}</th>${cells}</tr>`;
    }).join('');

    crosstableHtml = `
      <table class="custom-table crosstable">
        <thead><tr><th>Команда</th>${headerCols}</tr></thead>
        <tbody>${bodyRows}</tbody>
      </table>
    `;
  }

  container.innerHTML = `
    <div class="card">
      <div class="card-header-bar">
        <h3>📊 Турнирная таблица: ${escapeHtml(data.stage_name)}</h3>
        <a class="btn btn-secondary btn-sm" href="/api/tournament/${cid}/download/standings">📥 Standings (.csv)</a>
      </div>
      <div class="table-responsive">${renderGenericTable(data.standings || [])}</div>
    </div>

    <div class="card">
      <div class="card-header-bar">
        <h3>🏁 Шахматка результатов (CrossTable)</h3>
        <a class="btn btn-secondary btn-sm" href="/api/tournament/${cid}/download/crosstable">📥 Crosstable (.csv)</a>
      </div>
      <div class="table-responsive">${crosstableHtml}</div>
    </div>
  `;
}

// ==========================================
// УНИВЕРСАЛЬНЫЙ РЕНДЕР ТАБЛИЦ (с экранированием)
// ==========================================
function renderGenericTable(records) {
  if (!records || records.length === 0) {
    return '<p style="color:var(--text-dim); padding:1rem;">Данные отсутствуют</p>';
  }

  const keys = Object.keys(records[0]);
  const thead = keys.map(k => `<th>${escapeHtml(k)}</th>`).join('');
  const rows = records.map(r => {
    const cells = keys.map(k => `<td>${escapeHtml(r[k] !== null && r[k] !== undefined ? r[k] : '—')}</td>`).join('');
    return `<tr>${cells}</tr>`;
  }).join('');

  return `
    <table class="custom-table">
      <thead><tr>${thead}</tr></thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}
