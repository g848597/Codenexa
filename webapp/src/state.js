// Простое персистентное состояние приложения. Хранит ТОЛЬКО реальные действия
// пользователя в этой сессии/устройстве — никогда не подставляет фейковую историю
// (Модуль 0, правило №1). Новый пользователь всегда стартует с пустого состояния.

const STORAGE_KEY = 'codenexa_state_v1';

function loadRaw() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function saveRaw(state) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch { /* storage unavailable — app still works, just doesn't persist */ }
}

const defaults = {
  onboardingComplete: false,
  selectedInterest: null,   // выбор пользователя на шаге 2 онбординга
  connectedProducts: [],    // реальные подключения продуктов, начинаем с нуля
  referralCode: null,       // генерируется один раз, персистится локально
  invitedCount: 0,          // честный счётчик — растёт только через recordReferral()
};

let state = { ...defaults, ...(loadRaw() || {}) };

export function getState() {
  return state;
}

export function setOnboardingComplete(interestId) {
  state = { ...state, onboardingComplete: true, selectedInterest: interestId || null };
  saveRaw(state);
}

export function isOnboarded() {
  return !!state.onboardingComplete;
}

export function connectProduct(id) {
  if (state.connectedProducts.includes(id)) return;
  state = { ...state, connectedProducts: [...state.connectedProducts, id] };
  saveRaw(state);
}

export function isConnected(id) {
  return state.connectedProducts.includes(id);
}

export function connectedCount() {
  return state.connectedProducts.length;
}

// --- Реферальная система (Модуль 4) ---
// Код не выдумывается "красиво" — либо берём реальный Telegram user id (стабильный,
// проверяемый), либо, если приложение открыто вне Telegram, генерируем случайный
// локальный идентификатор и один раз сохраняем его — честно, без претензии на то,
// что это "настоящий" id пользователя.
export function getReferralCode(telegramUserId) {
  if (state.referralCode) return state.referralCode;
  const code = telegramUserId ? `cn_${telegramUserId}` : `cn_local_${Math.random().toString(36).slice(2, 10)}`;
  state = { ...state, referralCode: code };
  saveRaw(state);
  return code;
}

// Счётчик приглашённых НЕ увеличивается сам по себе — это фронтенд без бэкенда,
// реального трекинга переходов по ссылке здесь нет и быть не может без сервера.
// Функция оставлена как явная точка интеграции для будущего бота/API:
// вызвать recordReferral() из вебхука, когда придёт подтверждённое приглашение.
export function recordReferral() {
  state = { ...state, invitedCount: state.invitedCount + 1 };
  saveRaw(state);
}

export function getInvitedCount() {
  return state.invitedCount;
}
