// Генерирует эталонные значения calcQuote для сверки JS и Python.
// Запуск: node bot/quote_vectors.js
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const code = fs.readFileSync(path.join(__dirname, '..', 'app.js'), 'utf8');
const sandbox = {
  window: { TANITSU_CONFIG: {} },
  document: { readyState: 'loading', addEventListener() {} },
  module: { exports: {} },
  console,
};
vm.createContext(sandbox);
vm.runInContext(code, sandbox);
const { calcQuote } = sandbox.module.exports;

const pkgs = ['mech', 'game', 'full', 'map', 'ui', 'script'];
const addons = ['rush', 'extra', 'loc', 'support'];
const out = [];
for (const pkg of pkgs) {
  for (let mask = 0; mask < (1 << addons.length); mask++) {
    const chosen = addons.filter((_, i) => mask & (1 << i));
    const q = calcQuote(pkg, chosen);
    out.push({
      pkg,
      addons: chosen,
      price: q.price,
      min_days: q.minDays,
      max_days: q.maxDays,
      code: q.code,
    });
  }
}
fs.writeFileSync(path.join(__dirname, 'quote_vectors.json'), JSON.stringify(out, null, 1) + '\n', 'utf8');
console.log('vectors:', out.length);
