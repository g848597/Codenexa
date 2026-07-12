// ESLint flat config — webapp это plain ES modules (без бандлера/TS),
// поэтому конфиг намеренно минимальный: ловим реальные баги (необъявленные
// переменные, недостижимый код), не навязываем стиль (за это отвечает Prettier).
export default [
  {
    files: ["src/**/*.js"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      globals: {
        window: "readonly",
        document: "readonly",
        console: "readonly",
        fetch: "readonly",
        localStorage: "readonly",
        Telegram: "readonly",
        // Веб-платформенные глобалы, реально используемые в src/ (docsApp.js,
        // docsApi.js, telegram.js) — без них eslint ложно репортовал их как
        // "не определены" (no-undef), маскируя настоящие ошибки в том же выводе.
        FormData: "readonly",
        URL: "readonly",
        URLSearchParams: "readonly",
        setTimeout: "readonly",
        clearTimeout: "readonly",
        IntersectionObserver: "readonly",
        requestAnimationFrame: "readonly",
      },
    },
    rules: {
      "no-unused-vars": "warn",
      "no-undef": "error",
      "no-unreachable": "error",
      "no-console": "off",
    },
  },
];
