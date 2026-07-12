// Сопоставление свободного текста страны (админ вводит вручную, без выбора
// из списка — см. investorsAdmin.js) с ISO-2 кодом и флагом-эмодзи.
// Осознанно НЕ пытается угадывать: неизвестное название -> нейтральный
// глобус, а не пустая строка или ошибка (Правило №1 — ничего не выдумываем).

const CODE_BY_NAME = {
  // --- English ---
  usa: 'US',
  us: 'US',
  'united states': 'US',
  'united states of america': 'US',
  uk: 'GB',
  'united kingdom': 'GB',
  'great britain': 'GB',
  england: 'GB',
  germany: 'DE',
  france: 'FR',
  spain: 'ES',
  italy: 'IT',
  portugal: 'PT',
  netherlands: 'NL',
  holland: 'NL',
  belgium: 'BE',
  switzerland: 'CH',
  austria: 'AT',
  sweden: 'SE',
  norway: 'NO',
  denmark: 'DK',
  finland: 'FI',
  poland: 'PL',
  ireland: 'IE',
  greece: 'GR',
  'czech republic': 'CZ',
  czechia: 'CZ',
  hungary: 'HU',
  romania: 'RO',
  ukraine: 'UA',
  canada: 'CA',
  mexico: 'MX',
  brazil: 'BR',
  argentina: 'AR',
  chile: 'CL',
  colombia: 'CO',
  peru: 'PE',
  japan: 'JP',
  china: 'CN',
  'south korea': 'KR',
  korea: 'KR',
  india: 'IN',
  singapore: 'SG',
  'hong kong': 'HK',
  taiwan: 'TW',
  vietnam: 'VN',
  thailand: 'TH',
  indonesia: 'ID',
  malaysia: 'MY',
  philippines: 'PH',
  australia: 'AU',
  'new zealand': 'NZ',
  israel: 'IL',
  turkey: 'TR',
  türkiye: 'TR',
  uae: 'AE',
  'united arab emirates': 'AE',
  'saudi arabia': 'SA',
  qatar: 'QA',
  egypt: 'EG',
  'south africa': 'ZA',
  nigeria: 'NG',
  kenya: 'KE',
  russia: 'RU',
  kazakhstan: 'KZ',
  uzbekistan: 'UZ',
  azerbaijan: 'AZ',
  georgia: 'GE',
  armenia: 'AM',
  belarus: 'BY',
  kyrgyzstan: 'KG',
  tajikistan: 'TJ',
  latvia: 'LV',
  lithuania: 'LT',
  estonia: 'EE',
  cyprus: 'CY',
  luxembourg: 'LU',
  // --- Русские варианты ---
  сша: 'US',
  'соединённые штаты': 'US',
  'соединенные штаты': 'US',
  великобритания: 'GB',
  англия: 'GB',
  'соединённое королевство': 'GB',
  германия: 'DE',
  франция: 'FR',
  испания: 'ES',
  италия: 'IT',
  португалия: 'PT',
  нидерланды: 'NL',
  бельгия: 'BE',
  швейцария: 'CH',
  австрия: 'AT',
  швеция: 'SE',
  норвегия: 'NO',
  дания: 'DK',
  финляндия: 'FI',
  польша: 'PL',
  ирландия: 'IE',
  греция: 'GR',
  чехия: 'CZ',
  венгрия: 'HU',
  румыния: 'RO',
  украина: 'UA',
  канада: 'CA',
  мексика: 'MX',
  бразилия: 'BR',
  аргентина: 'AR',
  чили: 'CL',
  колумбия: 'CO',
  перу: 'PE',
  япония: 'JP',
  китай: 'CN',
  'южная корея': 'KR',
  корея: 'KR',
  индия: 'IN',
  сингапур: 'SG',
  гонконг: 'HK',
  тайвань: 'TW',
  вьетнам: 'VN',
  таиланд: 'TH',
  индонезия: 'ID',
  малайзия: 'MY',
  филиппины: 'PH',
  австралия: 'AU',
  'новая зеландия': 'NZ',
  израиль: 'IL',
  турция: 'TR',
  оаэ: 'AE',
  'объединённые арабские эмираты': 'AE',
  'объединенные арабские эмираты': 'AE',
  'саудовская аравия': 'SA',
  катар: 'QA',
  египет: 'EG',
  юар: 'ZA',
  нигерия: 'NG',
  кения: 'KE',
  россия: 'RU',
  казахстан: 'KZ',
  узбекистан: 'UZ',
  азербайджан: 'AZ',
  грузия: 'GE',
  армения: 'AM',
  беларусь: 'BY',
  белоруссия: 'BY',
  киргизия: 'KG',
  кыргызстан: 'KG',
  таджикистан: 'TJ',
  латвия: 'LV',
  литва: 'LT',
  эстония: 'EE',
  кипр: 'CY',
  люксембург: 'LU',
};

function codeToFlagEmoji(code) {
  const upper = code.toUpperCase();
  if (!/^[A-Z]{2}$/.test(upper)) return null;
  const points = [...upper].map((c) => 0x1f1e6 + (c.charCodeAt(0) - 65));
  return String.fromCodePoint(...points);
}

/**
 * @param {string} name - свободный текст страны, введённый админом
 * @returns {string} эмодзи-флаг или нейтральный глобус, если страна не распознана
 */
export function countryFlag(name) {
  const key = String(name ?? '')
    .trim()
    .toLowerCase();
  if (!key) return '🌐';
  const code = CODE_BY_NAME[key];
  if (!code) return '🌐';
  return codeToFlagEmoji(code) ?? '🌐';
}

/** Экспортируется отдельно для тестов и для потенциального переиспользования. */
export function isKnownCountry(name) {
  const key = String(name ?? '')
    .trim()
    .toLowerCase();
  return Object.prototype.hasOwnProperty.call(CODE_BY_NAME, key);
}
