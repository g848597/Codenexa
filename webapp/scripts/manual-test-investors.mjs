// Ручной интеграционный тест (jsdom) для шага 1 раздела "Инвесторы":
// анимированные счётчики + гео-разбивка по странам. Не часть CI (в проекте
// нет test runner'а), запускается вручную: node scripts/manual-test-investors.mjs
// Печатает PASS/FAIL по каждому assert и падает с кодом 1 при первом провале.
import { JSDOM } from 'jsdom';

let failures = 0;
function assert(cond, label) {
  if (cond) {
    console.log(`  PASS  ${label}`);
  } else {
    failures += 1;
    console.log(`  FAIL  ${label}`);
  }
}

async function withFreshDom(matchesReducedMotion) {
  const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost/' });
  const { window } = dom;

  // IntersectionObserver в jsdom не реализован — стаб, немедленно триггерящий
  // isIntersecting: true, чтобы можно было проверить реальный путь анимации.
  class FakeIntersectionObserver {
    constructor(cb) {
      this.cb = cb;
      this.observed = [];
    }
    observe(el) {
      this.observed.push(el);
      this.cb([{ target: el, isIntersecting: true }]);
    }
    unobserve() {}
  }
  window.IntersectionObserver = FakeIntersectionObserver;

  window.matchMedia = (query) => ({
    matches: query.includes('prefers-reduced-motion') ? matchesReducedMotion : false,
    addListener() {},
    removeListener() {},
  });

  // Фейковый requestAnimationFrame: планирует callback через реальный
  // setTimeout(0) (асинхронно, без риска переполнения стека рекурсией), но
  // передаёт СВОИ временные метки с шагом +200мс за "кадр" — так анимация
  // длительностью 900мс сходится за 4-5 (быстрых) тиков вместо ожидания
  // реальных 900мс в тесте.
  let simClock = 0;
  window.requestAnimationFrame = (cb) => {
    simClock += 200;
    return setTimeout(() => cb(simClock), 0);
  };

  global.window = window;
  global.document = window.document;
  global.IntersectionObserver = window.IntersectionObserver;
  global.requestAnimationFrame = window.requestAnimationFrame;
  global.localStorage = window.localStorage;

  window.fetch = async (url) => {
    if (String(url).includes('/api/investors')) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ investors: global.__TEST_INVESTORS__ }),
      };
    }
    throw new Error(`unexpected fetch: ${url}`);
  };
  global.fetch = window.fetch;

  return { dom, window };
}

async function testMainScenario() {
  console.log('\n[1] Основной сценарий: 6 стран, счётчики, гео-бар, XSS-имя');
  await withFreshDom(false);

  global.__TEST_INVESTORS__ = [
    {
      id: 1,
      name: 'Alice <script>alert(1)</script>',
      country: 'USA',
      investmentAmount: '$50k',
      status: 'published',
    },
    { id: 2, name: 'Bob', country: 'USA', status: 'published' },
    { id: 3, name: 'Carl', country: 'USA', status: 'published' },
    { id: 4, name: 'Dana', country: 'USA', status: 'published' },
    { id: 5, name: 'Eve', country: 'USA', status: 'published' },
    { id: 6, name: 'Fred', country: 'Germany', status: 'published' },
    { id: 7, name: 'Gina', country: 'Germany', status: 'published' },
    { id: 8, name: 'Hank', country: 'Germany', status: 'published' },
    { id: 9, name: 'Ivy', country: 'Germany', status: 'published' },
    { id: 10, name: 'Jack', country: 'Kazakhstan', status: 'published' },
    { id: 11, name: 'Kim', country: 'Kazakhstan', status: 'published' },
    { id: 12, name: 'Leo', country: 'Kazakhstan', status: 'published' },
    { id: 13, name: 'Mona', country: 'France', status: 'published' },
    { id: 14, name: 'Nick', country: 'Japan', status: 'published' },
    { id: 15, name: 'Опра <img src=x onerror=alert(1)>', country: 'Narnia', status: 'published' },
    { id: 16, name: 'NoCountry', country: '', status: 'published' },
  ];

  const { renderInvestors } = await import('../src/components/investors.js?scn=main');
  const container = document.createElement('div');
  document.body.appendChild(container);
  await renderInvestors(container);
  // Компонент рендерит асинхронно после await investorsApi.listPublic(), а
  // затем анимация счётчика идёт через несколько фейковых rAF-кадров
  // (см. withFreshDom) — даём достаточно macrotask-тиков на всё это.
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0));

  const total = container.querySelectorAll('.inv-card').length;
  assert(total === 16, `рендерит 16 карточек инвесторов (получено ${total})`);

  const countChips = [...container.querySelectorAll('.inv-stat-chip .n')];
  assert(countChips.length === 2, 'два stat-chip (инвесторы/страны)');
  assert(
    countChips[0].textContent === '16',
    `счётчик инвесторов анимировался до 16 (получено "${countChips[0].textContent}")`
  );
  assert(
    countChips[1].textContent === '6',
    `счётчик стран анимировался до 6 (получено "${countChips[1].textContent}")`
  );

  const segs = container.querySelectorAll('.inv-geo-seg');
  assert(segs.length === 6, `гео-бар: 5 топ-стран + 1 "other" сегмент (получено ${segs.length})`);

  const legendNames = [...container.querySelectorAll('.inv-geo-name')].map((e) => e.textContent);
  assert(
    legendNames.slice(0, 5).join(',') === 'USA,Germany,Kazakhstan,France,Japan',
    `легенда показывает топ-5 по убыванию: ${legendNames.slice(0, 5).join(', ')}`
  );
  assert(
    legendNames.length === 6,
    `легенда: 5 топ-стран + 1 агрегированная "ещё страны" (получено ${legendNames.length})`
  );
  assert(
    legendNames[5] === 'ещё страны',
    `последний пункт легенды — агрегат "ещё страны" (получено "${legendNames[5]}")`
  );
  const otherLegend = container.querySelector('.inv-geo-legend-item:last-child .inv-geo-count');
  assert(
    otherLegend && otherLegend.textContent === '1',
    `"остальные" агрегируют оставшуюся 1 страну (Narnia), получено ${otherLegend && otherLegend.textContent}`
  );

  const flags = [...container.querySelectorAll('.inv-geo-flag')].map((e) => e.textContent);
  assert(flags[0] === '🇺🇸', `флаг США верный (получено ${flags[0]})`);
  assert(flags[1] === '🇩🇪', `флаг Германии верный (получено ${flags[1]})`);
  assert(flags[2] === '🇰🇿', `флаг Казахстана верный (получено ${flags[2]})`);
  assert(
    flags[5] === '🌍',
    `неизвестная страна (агрегат) даёт нейтральный глобус (получено ${flags[5]})`
  );

  const html = container.innerHTML;
  assert(
    !html.includes('<script>alert(1)</script>'),
    'имя со <script> заэкранировано, не исполняется как тег'
  );
  assert(html.includes('&lt;script&gt;'), 'экранированный вариант присутствует как текст');
  assert(!/<img[^>]*onerror/.test(html), 'onerror-инъекция через имя не прошла как атрибут тега');
}

async function testReducedMotion() {
  console.log('\n[2] prefers-reduced-motion: счётчик выставляется мгновенно, без анимации');
  await withFreshDom(true);
  global.__TEST_INVESTORS__ = [{ id: 1, name: 'Solo', country: 'Japan', status: 'published' }];
  const { renderInvestors } = await import('../src/components/investors.js?scn=reduced');
  const container = document.createElement('div');
  document.body.appendChild(container);
  await renderInvestors(container);
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0));

  const countChips = [...container.querySelectorAll('.inv-stat-chip .n')];
  assert(
    countChips[0].textContent === '1',
    `при reduced motion счётчик инвесторов сразу "1" (получено "${countChips[0].textContent}")`
  );
  assert(
    countChips[1].textContent === '1',
    `при reduced motion счётчик стран сразу "1" (получено "${countChips[1].textContent}")`
  );
}

async function testEmptyState() {
  console.log('\n[3] Пустой список: 0/0, без гео-виджета, честный empty-state');
  await withFreshDom(false);
  global.__TEST_INVESTORS__ = [];
  const { renderInvestors } = await import('../src/components/investors.js?scn=empty');
  const container = document.createElement('div');
  document.body.appendChild(container);
  await renderInvestors(container);
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0));

  const countChips = [...container.querySelectorAll('.inv-stat-chip .n')];
  assert(countChips[0].textContent === '0', 'счётчик инвесторов = 0 при пустом списке');
  assert(countChips[1].textContent === '0', 'счётчик стран = 0 при пустом списке');
  assert(
    container.querySelectorAll('.inv-geo').length === 0,
    'гео-виджет не рендерится, если стран нет (честно, не рисуем пустой график)'
  );
  assert(
    container.querySelector('.inv-empty') !== null,
    'показан честный empty-state для карточек'
  );
}

async function testAmountChart() {
  console.log(
    '\n[4] Диаграмма сумм: мульти-валюта не складывается, XSS в имени, честный fallback формата'
  );
  await withFreshDom(false);
  global.__TEST_INVESTORS__ = [
    {
      id: 1,
      name: 'Alice <b>x</b>',
      country: 'USA',
      investmentAmountValue: 50000,
      currency: 'USD',
      status: 'published',
    },
    {
      id: 2,
      name: 'Bob',
      country: 'USA',
      investmentAmountValue: 20000,
      currency: 'USD',
      status: 'published',
    },
    {
      id: 3,
      name: 'Carl',
      country: 'USA',
      investmentAmountValue: 5000,
      currency: 'USD',
      status: 'published',
    },
    {
      id: 4,
      name: 'Dana',
      country: 'Germany',
      investmentAmountValue: 30000,
      currency: 'EUR',
      status: 'published',
    },
    { id: 5, name: 'NoAmount', country: 'Japan', status: 'published' }, // без суммы — не должен попасть в чарт
  ];
  const mod = await import('../src/components/investors.js?scn=chart');
  const { renderInvestors, formatAmount } = mod;
  const container = document.createElement('div');
  document.body.appendChild(container);
  await renderInvestors(container);
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0));

  const cards = container.querySelectorAll('.inv-amt-card');
  assert(cards.length === 2, `2 карточки валют (USD, EUR), получено ${cards.length}`);

  const totals = [...container.querySelectorAll('.inv-amt-total')].map((e) => e.textContent);
  assert(
    totals.some((tx) => tx.includes('75') && /US\$|\$/.test(tx)),
    `сумма USD посчитана как 75000 (50000+20000+5000), не смешана с EUR (получено: ${totals.join(' | ')})`
  );
  assert(
    totals.some((tx) => tx.includes('30') && /€/.test(tx)),
    `сумма EUR отдельно 30000, не в общей куче с USD (получено: ${totals.join(' | ')})`
  );

  const note = container.querySelector('.inv-amt-note');
  assert(note !== null, 'при >1 валюте показана честная оговорка о несмешивании сумм');

  const html = container.innerHTML;
  assert(!html.includes('<b>x</b>'), 'имя инвестора в диаграмме экранировано (XSS)');
  assert(
    html.includes('Alice &lt;b&gt;x&lt;/b&gt;'),
    'экранированный вариант имени присутствует как текст'
  );

  const barNames = [...container.querySelectorAll('.inv-amt-bar-name')].map((e) => e.textContent);
  assert(!barNames.includes('NoAmount'), 'инвестор без суммы не попал в бары диаграммы');

  const fallback = formatAmount(1000, 'ZZ');
  assert(
    fallback === '1000 ZZ',
    `formatAmount: fallback на невалидной валюте не роняет страницу (получено "${fallback}")`
  );
}

async function testNoAmountData() {
  console.log('\n[5] Ни у одного инвестора нет суммы+валюты — диаграмма честно не рендерится');
  await withFreshDom(false);
  global.__TEST_INVESTORS__ = [{ id: 1, name: 'Solo', country: 'Japan', status: 'published' }];
  const { renderInvestors } = await import('../src/components/investors.js?scn=nochart');
  const container = document.createElement('div');
  document.body.appendChild(container);
  await renderInvestors(container);
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0));

  assert(
    container.querySelectorAll('.inv-amt-chart').length === 0,
    'без структурированных сумм диаграмма не рисуется (не рисуем пустой график)'
  );
}

async function run() {
  await testMainScenario();
  await testReducedMotion();
  await testEmptyState();
  await testAmountChart();
  await testNoAmountData();

  console.log(`\n${failures === 0 ? 'ВСЕ ТЕСТЫ ПРОШЛИ' : `ПРОВАЛЕНО: ${failures}`}`);
  process.exit(failures === 0 ? 0 : 1);
}

run();
