import { initTelegram, getStartParam } from './telegram.js';
import { isOnboarded } from './state.js';
import { mountOnboarding } from './components/onboarding.js';
import { mountAuthCard } from './components/authCard.js';
import { openAccountApp } from './components/accountApp.js';
import { authApi, getToken, setToken, isRunningInsideTelegram } from './api/authApi.js';
import { renderHero } from './components/hero.js';
import { renderLedgerList } from './components/ledgerCard.js';
import { renderTimeline } from './components/timeline.js';
import { renderFlywheel } from './components/flywheelDiagram.js';
import { initTabs } from './components/tabs.js';
import { openProductView, rerenderOpenProductView } from './components/productDetail.js';
import { openDocsApp } from './components/docsApp.js';
import { openSportApp } from './components/sportApp.js';
import { renderPartners } from './components/partners.js';
import { renderInvestors } from './components/investors.js';
import { renderTrust } from './components/trust.js';
import { openLegalView, rerenderOpenLegalView } from './components/legal.js';
import { PRODUCTS } from './config/products.js';
import { ROADMAP } from './config/roadmap.js';
import { t, getLang, toggleLang } from './i18n.js';

// БАГ (найден при аудите), который чинит эта константа: applyStaticI18n()
// ниже читает CURRENT_MODULE, но эта переменная нигде не была объявлена —
// каждый вызов бросал необработанный ReferenceError. boot() — async-функция
// без try/catch вокруг вызова, поэтому это не просто ломало текст в футере:
// исключение останавливало boot() на этой же строке, и всё, что идёт после
// (renderApp(), renderTimeline(), renderPartners(), авторизация...), вообще
// не выполнялось. Значение "6" — по фактическому статусу в
// docs/codenexa-master-roadmap-prompt.md ("Модуль 6 — в работе").
const CURRENT_MODULE = '6';

// Один мини-апп — разные "двери" для разного трафика (CODENEXA_STRATEGY.md §2).
// Ссылка вида t.me/bot/app?startapp=sport открывает тот же мини-апп, но сразу
// на нужном экране, минуя каталог продуктов. Каждый новый источник трафика —
// одна строка здесь, без ветвления в остальном коде.
const START_PARAM_ROUTES = {
  sport: openSportApp,
  ai_sport: openSportApp,
  docs: openDocsApp,
  ai_docs: openDocsApp,
};

// Домашний каталог (Growth Console) остаётся входом по умолчанию — если
// параметра нет или он не распознан, ничего не делаем и показываем каталог.
function routeFromStartParam() {
  const param = getStartParam();
  if (!param) return false;
  const launch = START_PARAM_ROUTES[param.toLowerCase()];
  if (!launch) return false;
  launch();
  return true;
}

// --- Авторизация -----------------------------------------------------------
// Показываем карточку входа, только если ни один способ авторизации не
// сработал молча: (1) прилетел одноразовый код после Google/Яндекс-логина в
// внешнем браузере, (2) уже есть валидный сохранённый токен, (3) мы внутри
// Telegram — тогда initData уже подписана клиентом и логин происходит в один
// шаг без участия пользователя.
async function initAuthGate() {
  const param = getStartParam();
  if (param && param.startsWith('auth_')) {
    try {
      const result = await authApi.exchangeCode(param);
      setToken(result.token);
      return true;
    } catch {
      // Код мог протухнуть (истёк срок/уже использован) — просто продолжаем
      // обычную проверку авторизации ниже.
    }
  }

  if (getToken()) {
    try {
      await authApi.me();
      return true;
    } catch {
      setToken(null); // токен истёк/отозван — сессию сбрасываем и пробуем заново
    }
  }

  if (isRunningInsideTelegram()) {
    try {
      const result = await authApi.loginWithTelegram();
      setToken(result.token);
      return true;
    } catch {
      // Внутри Telegram, но initData не прошла проверку (бэкенд не настроен
      // или недоступен) — покажем карточку как запасной вариант.
    }
  }

  return false;
}

function handleLoggedOut() {
  setToken(null);
  document.querySelectorAll('.view').forEach((v) => v.classList.remove('active'));
  document.getElementById('view-dashboard').classList.add('active');
  document.querySelectorAll('.tab').forEach((t) => t.classList.remove('active'));
  document.querySelector('.tab[data-view="dashboard"]')?.classList.add('active');
  mountAuthCard(document.getElementById('auth-root'), () => {});

  // Токен сброшен — если админ-панель была смонтирована для предыдущей
  // сессии, убираем её немедленно, не дожидаясь следующего boot().
  const adminMount = document.getElementById('inv-admin-mount');
  if (adminMount) adminMount.innerHTML = '';
  investorsAdminMounted = false;
}

function applyStaticI18n() {
  document.documentElement.lang = getLang();
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  document.getElementById('stage-count').textContent = t('products_count', PRODUCTS.length);
  document.getElementById('progress-footer').textContent = t('footer_status', CURRENT_MODULE);
}

// Раздел "Инвесторы" держит два независимых узла внутри view-investors:
// админ-панель (монтируется один раз, только для isAdmin) и публичную сетку
// карточек (перерисовывается на смену языка/после правок в админке). Если бы
// обе части жили в одном innerHTML, ре-рендер публичной сетки стирал бы уже
// смонтированную админ-панель — отсюда разделение на два independent mount-узла.
let investorsAdminMounted = false;

function ensureInvestorsMounts() {
  const view = document.getElementById('view-investors');
  if (!view.dataset.mounted) {
    view.innerHTML = '<div id="inv-admin-mount"></div><div id="inv-public-mount"></div>';
    view.dataset.mounted = '1';
  }
  return {
    adminMount: document.getElementById('inv-admin-mount'),
    publicMount: document.getElementById('inv-public-mount'),
  };
}

async function renderInvestorsView() {
  const { publicMount } = ensureInvestorsMounts();
  await renderInvestors(publicMount);
}

// Админ-панель грузится динамическим import() — обычные посетители никогда
// не скачивают её код, только пользователи из allow-list (проверка isAdmin
// приходит из /api/auth/me, реальная защита всё равно на бэкенде).
async function mountInvestorsAdminIfNeeded() {
  if (investorsAdminMounted) return;
  try {
    const { user } = await authApi.me();
    if (!user || !user.isAdmin) return;
    const { adminMount } = ensureInvestorsMounts();
    const { mountInvestorsAdmin } = await import('./components/investorsAdmin.js');
    mountInvestorsAdmin(adminMount, { onChange: renderInvestorsView });
    investorsAdminMounted = true;
  } catch {
    // Не авторизован / не админ / бэкенд недоступен — молча ничего не монтируем.
  }
}

function renderApp() {
  const heroRoot = document.getElementById('hero-root');
  const ledgerRoot = document.getElementById('ledger-list');

  renderHero(heroRoot, renderApp); // onChange re-renders whole dashboard after a real action
  renderLedgerList(ledgerRoot, PRODUCTS, renderApp, openProductView);

  document.getElementById('stage-count').textContent = t('products_count', PRODUCTS.length);
}

async function boot() {
  initTelegram();
  initTabs();
  applyStaticI18n();
  renderApp();
  renderTimeline(document.getElementById('timeline-list'), ROADMAP);
  renderFlywheel(document.getElementById('flywheel-root'));
  renderPartners(document.getElementById('view-partners'));
  renderInvestorsView();
  renderTrust(document.getElementById('view-trust'));

  document.getElementById('lang-toggle').addEventListener('click', () => {
    toggleLang();
    applyStaticI18n();
    renderApp(); // hero + ledger cards contain translated chrome, re-render with new language
    renderTimeline(document.getElementById('timeline-list'), ROADMAP);
    renderFlywheel(document.getElementById('flywheel-root'));
    renderPartners(document.getElementById('view-partners'));
    renderInvestorsView();
    renderTrust(document.getElementById('view-trust'));
    rerenderOpenProductView(); // if a product section is currently open, refresh it in place
    rerenderOpenLegalView(); // if the legal/documents section is currently open, refresh it in place
  });

  document.getElementById('footer-legal-link').addEventListener('click', openLegalView);

  document
    .getElementById('tab-account')
    .addEventListener('click', () => openAccountApp(handleLoggedOut));

  // Умный вход по deep-link'у — если пользователь пришёл по прямой ссылке на
  // конкретный продукт, открываем его сразу, поверх уже отрендеренного каталога.
  routeFromStartParam();

  if (!isOnboarded()) {
    const obRoot = document.getElementById('onboarding-root');
    mountOnboarding(obRoot, () => {
      renderApp(); // re-render dashboard with personalized state right after onboarding
    });
  }

  const authed = await initAuthGate();
  if (!authed) {
    mountAuthCard(document.getElementById('auth-root'), () => {
      // Карточка сама себя очищает после успешного входа (см. authCard.js).
      mountInvestorsAdminIfNeeded(); // на случай если только что вошёл админ
    });
  } else {
    mountInvestorsAdminIfNeeded();
  }
}

document.addEventListener('DOMContentLoaded', boot);
