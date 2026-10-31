// BBF Analytics Client App (Pure Vanilla JS for Maximum Speed & 0 Lag)
const state = {
  activeTab: 'home',
  daysBack: 7,
  daysForward: 7,
  autoRefresh: false,
  autoRefreshTimer: null,
  selectedGameId: null,
  selectedTeamId: null,
  progressionChart: null,
  leadChart: null
};

// ==========================================
// INITIALIZATION & TAB ROUTING
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
  initTabs();
  initAutoRefresh();
  loadActiveComps();

  // Обработчики кнопок
  document.getElementById('btn-home-refresh')?.addEventListener('click', () => loadActiveComps(true));
  document.getElementById('btn-calendar-search')?.addEventListener('click', loadCalendar);
  document.getElementById('btn-match-parse')?.addEventListener('click', () => {
    const gid = document.getElementById('match-game-id').value.trim();
    if (gid) loadMatchDetails(gid);
  });
  document.getElementById('btn-team-parse')?.addEventListener('click', () => {
    const tid = document.getElementById('team-id-input').value.trim();
    if (tid) loadTeamDetails(tid);
  });
  document.getElementById('btn-tour-find-stages')?.addEventListener('click', loadTournamentStages);
  document.getElementById('btn-tour-calculate')?.addEventListener('click', calculateTournament);
});

function initTabs() {
  document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      const target = tab.dataset.tab;
      switchTab(target);
    });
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

// Быстрый переход к матчу
function navigateToMatch(gameId) {
  state.selectedGameId = gameId;
  const input = document.getElementById('match-game-id');
  if (input) input.value = gameId;
  switchTab('match');
  loadMatchDetails(gameId);
}

// Быстрый переход к календарю турнира
function navigateToCalendar(compId) {
  const input = document.getElementById('cal-comp-id');
  if (input) input.value = compId;
  switchTab('calendar');
  loadCalendar();
}

// ==========================================
// 1. ГЛАВНАЯ СТРАНИЦА: АКТИВНЫЕ ТУРНИРЫ
// ==========================================
async function loadActiveComps(force = false) {
  const container = document.getElementById('active-comps-list');
  const dBack = document.getElementById('home-days-back')?.value || 7;
  const dFwd = document.getElementById('home-days-fwd')?.value || 7;

  container.innerHTML = `
    <div class="loading-overlay">
      <div class="spinner"></div>
      <p>Сканирование активных турниров БФБ...</p>
    </div>
  `;

  try {
    const res = await fetch(`/api/comps/active?days_back=${dBack}&days_forward=${dFwd}&force_refresh=${force}`);
    const data = await res.json();
    renderActiveComps(data.competitions || []);
  } catch (err) {
    container.innerHTML = `
      <div class="card" style="border-color: var(--accent-red);">
        <p style="color: var(--accent-red);">⚠️ Ошибка при загрузке турниров: ${err.message}</p>
      </div>
    `;
  }
}

function renderActiveComps(comps) {
  const container = document.getElementById('active-comps-list');
  if (!comps || comps.length === 0) {
    container.innerHTML = `
      <div class="card">
        <p style="color: var(--text-muted);">Активных турниров в выбранном окне не найдено. Попробуйте расширить диапазон дней.</p>
      </div>
    `;
    return;
  }

  let html = '';
  comps.forEach((comp, idx) => {
    const hasLive = comp.games?.some(g => g.GameStatus === 2);
    const cardClass = hasLive ? 'comp-card live-glow' : 'comp-card';
    const liveBadge = hasLive ? '<span class="badge-live-pulse"><span class="pulse-dot"></span> LIVE ИДЁТ</span>' : '';

    html += `
      <div class="card ${cardClass}">
        <div class="card-header-bar">
          <div>
            <h3 style="font-size: 1.25rem; font-weight: 800; display:flex; align-items:center; gap:0.5rem;">
              🏆 ${comp.name} · <span style="color: var(--accent-orange); font-size: 1rem;">${comp.section}</span> ${liveBadge}
            </h3>
            <p style="font-size: 0.8rem; color: var(--text-dim); margin-top: 0.2rem;">
              ID турнира: <code>${comp.comp_id}</code> · Матчей в периоде: <b>${comp.games_count}</b>
            </p>
          </div>
          <button class="btn btn-secondary btn-sm" onclick="navigateToCalendar('${comp.comp_id}')">
            📅 В календарь
          </button>
        </div>

        <p style="font-size: 0.78rem; text-transform: uppercase; font-weight: 700; color: var(--text-dim); margin-top: 0.8rem;">
          ⚡ Быстрый переход к матчам из диапазона:
        </p>

        <div class="quick-match-grid">
          ${renderQuickMatches(comp.games || [], comp.comp_id)}
        </div>
      </div>
    `;
  });

  container.innerHTML = html;
}

function renderQuickMatches(games, compId) {
  if (!games || games.length === 0) return '<p style="color: var(--text-dim);">Матчей нет</p>';

  // До 6 матчей для аккуратного UI
  const subset = games.slice(0, 6);
  return subset.map(g => {
    const isLive = g.GameStatus === 2;
    const isDone = g.GameStatus === 1;
    const cardClass = isLive ? 'match-btn-card live-card' : 'match-btn-card';

    let icon = '⏳';
    let scoreText = g.GameTimeMsk || g.GameTime || '--:--';

    if (isLive) {
      icon = '🔴';
      scoreText = `${g.ScoreA || 0}:${g.ScoreB || 0} LIVE`;
    } else if (isDone) {
      icon = '✅';
      scoreText = `${g.ScoreA || 0}:${g.ScoreB || 0}`;
    }

    const teamA = (g.ShortTeamNameAru || g.TeamNameAru || 'Команда 1').trim();
    const teamB = (g.ShortTeamNameBru || g.TeamNameBru || 'Команда 2').trim();

    return `
      <div class="${cardClass}" onclick="navigateToMatch('${g.GameID}')">
        <div class="match-card-teams">
          <span>${teamA}</span>
          <span class="match-card-score">${scoreText}</span>
        </div>
        <div class="match-card-teams" style="color: var(--text-muted);">
          <span>${teamB}</span>
        </div>
        <div class="match-card-meta">
          <span>${icon} ${g.GameDate || ''}</span>
          <span>ID: ${g.GameID}</span>
        </div>
      </div>
    `;
  }).join('');
}

// Автообновление LIVE без дергания интерфейса
function initAutoRefresh() {
  const toggle = document.getElementById('auto-refresh-toggle');
  toggle?.addEventListener('change', (e) => {
    state.autoRefresh = e.target.checked;
    if (state.autoRefresh) {
      startAutoRefresh();
    } else {
      stopAutoRefresh();
    }
  });
}

function startAutoRefresh() {
  stopAutoRefresh();
  state.autoRefreshTimer = setInterval(async () => {
    if (state.activeTab === 'home') {
      try {
        const dBack = document.getElementById('home-days-back')?.value || 7;
        const dFwd = document.getElementById('home-days-fwd')?.value || 7;
        const res = await fetch(`/api/comps/refresh-live?days_back=${dBack}&days_forward=${dFwd}`);
        const data = await res.json();
        if (data.competitions) {
          renderActiveComps(data.competitions);
        }
      } catch (err) {
        console.warn('Auto refresh error:', err);
      }
    }
  }, 30000); // каждые 30 секунд
}

function stopAutoRefresh() {
  if (state.autoRefreshTimer) {
    clearInterval(state.autoRefreshTimer);
    state.autoRefreshTimer = null;
  }
}

// ==========================================
// 2. КАЛЕНДАРЬ МАТЧЕЙ
// ==========================================
async function loadCalendar() {
  const compId = document.getElementById('cal-comp-id').value.trim();
  if (!compId) {
    alert('Пожалуйста, введите ID турнира');
    return;
  }

  const container = document.getElementById('calendar-results');
  const dBack = document.getElementById('cal-days-back').value || 14;
  const dFwd = document.getElementById('cal-days-fwd').value || 14;

  container.innerHTML = `
    <div class="loading-overlay">
      <div class="spinner"></div>
      <p>Загрузка календаря матчей...</p>
    </div>
  `;

  try {
    const res = await fetch(`/api/calendar?comp_id=${compId}&days_back=${dBack}&days_forward=${dFwd}`);
    const data = await res.json();
    renderCalendarTable(data.matches || [], compId);
  } catch (err) {
    container.innerHTML = `<div class="card"><p style="color:var(--accent-red)">Ошибка: ${err.message}</p></div>`;
  }
}

function renderCalendarTable(matches, compId) {
  const container = document.getElementById('calendar-results');
  if (!matches || matches.length === 0) {
    container.innerHTML = `<div class="card"><p style="color:var(--text-muted)">Матчи не найдены для указанного турнира.</p></div>`;
    return;
  }

  let rows = matches.map(m => {
    let statusBadge = `<span style="color:var(--text-dim)">⏳ ${m.status}</span>`;
    if (m.status === 'LIVE') statusBadge = `<span style="color:var(--accent-red); font-weight:bold;">🔴 LIVE</span>`;
    if (m.status === 'ЗАВЕРШЕН') statusBadge = `<span style="color:var(--accent-green)">✅ ЗАВЕРШЕН</span>`;

    return `
      <tr>
        <td><b>${m.id}</b></td>
        <td>${m.date} <small style="color:var(--text-dim)">(${m.day})</small></td>
        <td><b>${m.team_a}</b></td>
        <td style="color:var(--accent-orange); font-weight:800; font-size:1rem;">${m.score}</td>
        <td><b>${m.team_b}</b></td>
        <td>${statusBadge}</td>
        <td><small style="color:var(--text-muted)">${m.tournament}</small></td>
        <td>
          <button class="btn btn-primary btn-sm" onclick="navigateToMatch('${m.id}')">
            🏀 Парсить
          </button>
        </td>
      </tr>
    `;
  }).join('');

  container.innerHTML = `
    <div class="card">
      <div class="card-header-bar">
        <h4>Найдено матчей: ${matches.length}</h4>
      </div>
      <div class="table-responsive">
        <table class="custom-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Дата</th>
              <th>Хозяева</th>
              <th>Счёт / Время</th>
              <th>Гости</th>
              <th>Статус</th>
              <th>Турнир</th>
              <th>Действие</th>
            </tr>
          </thead>
          <tbody>
            ${rows}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

// ==========================================
// 3. МАТЧ (СВОДКА, ИГРОКИ, КОМАНДЫ, PBP, ГРАФИКИ)
// ==========================================
async function loadMatchDetails(gameId) {
  const container = document.getElementById('match-details-container');
  container.innerHTML = `
    <div class="loading-overlay">
      <div class="spinner"></div>
      <p>Сбор полной статистики матча ${gameId}...</p>
    </div>
  `;

  try {
    const [detailsRes, foulsRes, pbpRes] = await Promise.all([
      fetch(`/api/match/${gameId}/details`),
      fetch(`/api/match/${gameId}/fouls`),
      fetch(`/api/match/${gameId}/pbp`)
    ]);

    const details = await detailsRes.json();
    const fouls = await foulsRes.json();
    const pbp = await pbpRes.json();

    renderMatchView(gameId, details, fouls, pbp);
    loadMatchCharts(gameId);
  } catch (err) {
    container.innerHTML = `
      <div class="card" style="border-color:var(--accent-red);">
        <p style="color:var(--accent-red)">Ошибка при обработке матча: ${err.message}</p>
      </div>
    `;
  }
}

function renderMatchView(gameId, details, fouls, pbp) {
  const container = document.getElementById('match-details-container');
  const sum = details.summary || {};

  container.innerHTML = `
    <!-- SCOREBOARD HEADER -->
    <div class="match-scoreboard">
      <div class="scoreboard-meta">${sum.tournament || 'Баскетбол Беларусь'} · ${sum.datetime || ''}</div>
      <div class="scoreboard-teams-row">
        <div class="team-block">
          <div class="team-block-name">${sum.team_a || 'Команда 1'}</div>
        </div>
        <div class="score-center-block">
          <div class="final-score">${sum.score_final || '0:0'}</div>
          <div class="periods-breakdown">Периоды: ${sum.score_periods || '—'}</div>
        </div>
        <div class="team-block">
          <div class="team-block-name">${sum.team_b || 'Команда 2'}</div>
        </div>
      </div>
      <div class="scoreboard-details">
        <span>📍 ${sum.location || 'Не указано'}</span>
        <span>👥 Зрители: ${sum.spectators || '—'}</span>
        <span>⚖️ Судьи: ${sum.referees || '—'}</span>
        <span>📋 Комиссар: ${sum.commissioner || '—'}</span>
      </div>
    </div>

    <!-- EXPORT CSV BAR -->
    <div class="card">
      <div class="card-header-bar">
        <h4>📥 Экспорт протоколов матча в CSV:</h4>
        <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
          <a class="btn btn-secondary btn-sm" href="/api/match/${gameId}/download/players">Игроки (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gameId}/download/teams">Команды (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gameId}/download/info">Инфо о матче (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gameId}/download/pbp">Play-by-play (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/match/${gameId}/download/fouls">Фолы (.csv)</a>
        </div>
      </div>
    </div>

    <!-- CHARTS SECTION -->
    <div class="card">
      <h3 style="margin-bottom:0.5rem;">📈 Графики динамики матча</h3>
      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(400px, 1fr)); gap:1.5rem;">
        <div>
          <h5 style="color:var(--text-muted); margin-bottom:0.5rem;">Прогрессия счёта во времени</h5>
          <div class="chart-container"><canvas id="chart-progression"></canvas></div>
        </div>
        <div>
          <h5 style="color:var(--text-muted); margin-bottom:0.5rem;">Lead Tracker (Разница очков)</h5>
          <div class="chart-container"><canvas id="chart-lead"></canvas></div>
        </div>
      </div>
    </div>

    <!-- PLAYERS TABLE -->
    <div class="card">
      <h3 style="margin-bottom:1rem;">🏀 Статистика игроков</h3>
      <div class="table-responsive">
        ${renderGenericTable(details.players || [])}
      </div>
    </div>

    <!-- TEAMS TOTAL TABLE -->
    <div class="card">
      <h3 style="margin-bottom:1rem;">🏢 Суммарная статистика команд</h3>
      <div class="table-responsive">
        ${renderGenericTable(details.teams || [])}
      </div>
    </div>

    <!-- PLAY BY PLAY -->
    <div class="card">
      <div class="card-header-bar">
        <h3>📝 Play-by-Play протокол (${pbp.total || 0} событий)</h3>
      </div>
      <div class="table-responsive" style="max-height: 480px;">
        ${renderGenericTable(pbp.events || [])}
      </div>
    </div>

    <!-- FOULS LIST -->
    <div class="card">
      <h3 style="margin-bottom:1rem;">🟨 Фолы матча (${fouls.total || 0})</h3>
      <div class="table-responsive" style="max-height: 400px;">
        ${renderGenericTable(fouls.fouls || [])}
      </div>
    </div>
  `;
}

// Построение интерактивных графиков через Chart.js
async function loadMatchCharts(gameId) {
  try {
    const res = await fetch(`/api/match/${gameId}/charts-data`);
    if (!res.ok) return;
    const data = await res.json();

    const ctxProg = document.getElementById('chart-progression');
    const ctxLead = document.getElementById('chart-lead');

    if (state.progressionChart) state.progressionChart.destroy();
    if (state.leadChart) state.leadChart.destroy();

    // Форматируем метки времени до 1 знака (напр. 12.5 вместо 12.566666666666666)
    const formattedLabels = (data.time_points || []).map(t => {
      const num = Number(t);
      return isNaN(num) ? t : Math.round(num * 10) / 10;
    });

    // Chart 1: Progression
    state.progressionChart = new Chart(ctxProg, {
      type: 'line',
      data: {
        labels: formattedLabels,
        datasets: [
          {
            label: data.team1,
            data: data.score_a,
            borderColor: '#0ea5e9',
            backgroundColor: 'transparent',
            stepped: true,
            borderWidth: 2.5,
            pointRadius: 0
          },
          {
            label: data.team2,
            data: data.score_b,
            borderColor: '#ff5722',
            backgroundColor: 'transparent',
            stepped: true,
            borderWidth: 2.5,
            pointRadius: 0
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { 
            title: { display: true, text: 'Минуты матча', color: '#64748b' }, 
            grid: { color: 'rgba(255,255,255,0.05)' },
            ticks: {
              maxTicksLimit: 12,
              callback: function(val, index) {
                const label = this.getLabelForValue(val);
                return label ? `${label}'` : '';
              }
            }
          },
          y: { title: { display: true, text: 'Очки', color: '#64748b' }, grid: { color: 'rgba(255,255,255,0.05)' } }
        },
        plugins: {
          legend: { labels: { color: '#f8fafc' } }
        }
      }
    });

    // Chart 2: Lead Tracker
    state.leadChart = new Chart(ctxLead, {
      type: 'line',
      data: {
        labels: formattedLabels,
        datasets: [{
          label: 'Разница (+ Team1 / - Team2)',
          data: data.lead_margin,
          borderColor: '#f59e0b',
          backgroundColor: 'rgba(245, 158, 11, 0.25)',
          fill: true,
          stepped: true,
          borderWidth: 2,
          pointRadius: 0
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { 
            title: { display: true, text: 'Минуты матча', color: '#64748b' }, 
            grid: { color: 'rgba(255,255,255,0.05)' },
            ticks: {
              maxTicksLimit: 12,
              callback: function(val, index) {
                const label = this.getLabelForValue(val);
                return label ? `${label}'` : '';
              }
            }
          },
          y: { title: { display: true, text: 'Разница очков', color: '#64748b' }, grid: { color: 'rgba(255,255,255,0.05)' } }
        },
        plugins: {
          legend: { labels: { color: '#f8fafc' } }
        }
      }
    });

  } catch (err) {
    console.warn('Charts load warning:', err);
  }
}

// ==========================================
// 4. КОМАНДА: РОСТЕР, ТРЕНЕРЫ, СТАТИСТИКА
// ==========================================
async function loadTeamDetails(teamId) {
  const container = document.getElementById('team-results-container');
  const minGames = document.getElementById('team-min-games').value || 5;

  container.innerHTML = `
    <div class="loading-overlay">
      <div class="spinner"></div>
      <p>Парсинг данных команды ${teamId}...</p>
    </div>
  `;

  try {
    const res = await fetch(`/api/team/${teamId}/parse?min_games=${minGames}`);
    const data = await res.json();
    renderTeamView(data);
  } catch (err) {
    container.innerHTML = `<div class="card"><p style="color:var(--accent-red)">Ошибка: ${err.message}</p></div>`;
  }
}

function renderTeamView(data) {
  const container = document.getElementById('team-results-container');

  let prevSeasonHtml = '';
  if (data.has_previous) {
    prevSeasonHtml = `
      <div class="card" style="border-left: 4px solid var(--accent-blue);">
        <div class="card-header-bar">
          <div>
            <h3>📈 Статистика за прошлый сезон: ${data.prev_comp_name} (${data.prev_season_name})</h3>
            <p style="font-size:0.8rem; color:var(--text-dim)">Автоматически подтянуто, так как в текущем сезоне сыграно мало матчей</p>
          </div>
        </div>
        <div class="table-responsive">
          ${renderGenericTable(data.stats_prev || [])}
        </div>
      </div>
    `;
  }

  container.innerHTML = `
    <div class="card" style="border-left: 4px solid var(--accent-orange);">
      <div class="card-header-bar">
        <div>
          <h2 style="font-size: 1.6rem; font-weight: 800;">🏀 ${data.team_name}</h2>
          <p style="color: var(--text-muted); font-size: 0.88rem;">
            Сезон: <b>${data.season_name}</b> | Турнир: <b>${data.comp_name}</b>
          </p>
        </div>
        <div style="display:flex; gap:0.5rem;">
          <a class="btn btn-secondary btn-sm" href="/api/team/${data.team_id}/download/roster">Ростер (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/team/${data.team_id}/download/coaches">Тренеры (.csv)</a>
          <a class="btn btn-secondary btn-sm" href="/api/team/${data.team_id}/download/stats">Статистика (.csv)</a>
        </div>
      </div>

      <div class="metric-row">
        <div class="metric-pill">
          <span class="metric-pill-label">Игроков в ростере</span>
          <span class="metric-pill-value">${data.counts?.players || 0}</span>
        </div>
        <div class="metric-pill">
          <span class="metric-pill-label">Тренеры и персонал</span>
          <span class="metric-pill-value">${data.counts?.coaches || 0}</span>
        </div>
        <div class="metric-pill">
          <span class="metric-pill-label">Игр в турнире</span>
          <span class="metric-pill-value">${data.counts?.games || 0}</span>
        </div>
      </div>
    </div>

    <!-- ROSTER TABLE -->
    <div class="card">
      <h3 style="margin-bottom:1rem;">📋 Состав команды (Ростер)</h3>
      <div class="table-responsive">
        ${renderGenericTable(data.roster || [])}
      </div>
    </div>

    <!-- COACHES TABLE -->
    <div class="card">
      <h3 style="margin-bottom:1rem;">🧑‍🏫 Тренерский штаб и персонал</h3>
      <div class="table-responsive">
        ${renderGenericTable(data.coaches || [])}
      </div>
    </div>

    <!-- CURRENT SEASON STATS -->
    <div class="card">
      <h3 style="margin-bottom:1rem;">📈 Статистика игроков (${data.comp_name})</h3>
      <div class="table-responsive">
        ${data.stats && data.stats.length > 0 ? renderGenericTable(data.stats) : '<p style="color:var(--text-dim); padding:1rem;">Статистика за текущий сезон пока отсутствует</p>'}
      </div>
    </div>

    ${prevSeasonHtml}
  `;
}

// ==========================================
// 5. ТУРНИР: ТАБЛИЦА И ШАХМАТКА
// ==========================================
async function loadTournamentStages() {
  const rootId = document.getElementById('tour-root-id').value.trim();
  if (!rootId) return alert('Введите ID сезона');

  const container = document.getElementById('tour-stages-list');
  container.innerHTML = '<div class="spinner" style="margin:1rem auto;"></div>';

  try {
    const res = await fetch(`/api/tournament/stages?root_id=${rootId}`);
    const stages = await res.json();

    if (!stages || stages.length === 0) {
      container.innerHTML = '<p style="color:var(--text-muted)">Этапы не найдены</p>';
      return;
    }

    let selectHtml = `
      <div style="display:flex; gap:0.5rem; align-items:center; margin-top:0.75rem;">
        <select id="stage-select-dropdown" class="form-control" style="flex:1;">
          ${stages.map((s, i) => `<option value="${s.id}" data-name="${s.name}">${i+1}. ${s.name} (ID: ${s.id})</option>`).join('')}
        </select>
      </div>
    `;
    container.innerHTML = selectHtml;
    document.getElementById('tour-calc-block').style.display = 'block';
  } catch (err) {
    container.innerHTML = `<p style="color:var(--accent-red)">Ошибка: ${err.message}</p>`;
  }
}

async function calculateTournament() {
  const dropdown = document.getElementById('stage-select-dropdown');
  if (!dropdown) return;

  const compId = dropdown.value;
  const stageName = dropdown.options[dropdown.selectedIndex].dataset.name || "tournament";

  const container = document.getElementById('tournament-results-container');
  container.innerHTML = `
    <div class="loading-overlay">
      <div class="spinner"></div>
      <p>Расчёт турнирной таблицы и шахматки для "${stageName}"...</p>
    </div>
  `;

  try {
    const res = await fetch(`/api/tournament/calculate?comp_id=${compId}&stage_name=${encodeURIComponent(stageName)}`);
    const data = await res.json();
    renderTournamentView(data);
  } catch (err) {
    container.innerHTML = `<div class="card"><p style="color:var(--accent-red)">Ошибка: ${err.message}</p></div>`;
  }
}

function renderTournamentView(data) {
  const container = document.getElementById('tournament-results-container');
  const safeName = data.stage_name.replace(/ /g, '_').replace(/\//g, '-');

  // Отрисовка шахматки
  let crosstableHtml = '<p style="color:var(--text-dim)">Шахматка пуста</p>';
  if (data.crosstable && data.crosstable.teams && data.crosstable.teams.length > 0) {
    const teams = data.crosstable.teams;
    const headerCols = teams.map(t => `<th>${t}</th>`).join('');
    const bodyRows = data.crosstable.rows.map(r => {
      const cells = r.scores.map(s => {
        const isDiag = s === '---';
        const cls = isDiag ? 'crosstable-diag' : '';
        return `<td class="${cls}">${s.replace(/\n/g, '<br>')}</td>`;
      }).join('');
      return `<tr><th>${r.team}</th>${cells}</tr>`;
    }).join('');

    crosstableHtml = `
      <table class="custom-table crosstable">
        <thead>
          <tr><th>Команда</th>${headerCols}</tr>
        </thead>
        <tbody>
          ${bodyRows}
        </tbody>
      </table>
    `;
  }

  container.innerHTML = `
    <!-- STANDINGS -->
    <div class="card">
      <div class="card-header-bar">
        <h3>📊 Турнирная таблица: ${data.stage_name}</h3>
        <a class="btn btn-secondary btn-sm" href="/api/tournament/download/${data.comp_id}/${safeName}/standings">
          📥 Скачать Standings (.csv)
        </a>
      </div>
      <div class="table-responsive">
        ${renderGenericTable(data.standings || [])}
      </div>
    </div>

    <!-- CROSSTABLE -->
    <div class="card">
      <div class="card-header-bar">
        <h3>🏁 Шахматка результатов (CrossTable)</h3>
        <a class="btn btn-secondary btn-sm" href="/api/tournament/download/${data.comp_id}/${safeName}/crosstable">
          📥 Скачать Crosstable (.csv)
        </a>
      </div>
      <div class="table-responsive">
        ${crosstableHtml}
      </div>
    </div>
  `;
}

// ==========================================
// UTILITY: УНИВЕРСАЛЬНЫЙ РЕНДЕР ТАБЛИЦ
// ==========================================
function renderGenericTable(records) {
  if (!records || records.length === 0) {
    return '<p style="color:var(--text-dim); padding:1rem;">Данные отсутствуют</p>';
  }

  const keys = Object.keys(records[0]);
  const thead = keys.map(k => `<th>${k}</th>`).join('');
  const rows = records.map(r => {
    const cells = keys.map(k => `<td>${r[k] !== null && r[k] !== undefined ? r[k] : '—'}</td>`).join('');
    return `<tr>${cells}</tr>`;
  }).join('');

  return `
    <table class="custom-table">
      <thead><tr>${thead}</tr></thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}
