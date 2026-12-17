/* Tanitsu Studio — интерактив витрины: калькулятор, кейсы, навигация. */
(function () {
  'use strict';

  var CFG = Object.assign(
    {
      botUsername: 'tanitsu_studio_bot',
      botUrl: 'https://t.me/tanitsu_studio_bot',
      telegramOwner: '',
      email: '',
      kworkUrl: '',
      funpayUrl: '',
      avitoUrl: ''
    },
    window.TANITSU_CONFIG || {}
  );

  var BOT_BASE = 'https://t.me/' + CFG.botUsername;

  function startUrl(payload) {
    return BOT_BASE + '?start=' + encodeURIComponent(payload);
  }

  /* ======================================================================
     Данные: пакеты, дополнения, кейсы
     ====================================================================== */

  var PACKAGES = {
    mech: {
      title: 'Механика',
      desc: 'Одна игровая механика под ключ: серверная логика, HUD и сохранение прогресса.',
      price: 2900, min: 2, max: 3
    },
    game: {
      title: 'Игра',
      desc: 'Играбельный плейс с полным циклом, экономикой и магазином.',
      price: 9900, min: 5, max: 7
    },
    full: {
      title: 'Под ключ',
      desc: 'Игра, публикация в Roblox, оформление и монетизация.',
      price: 19900, min: 7, max: 10
    },
    map: {
      title: 'Карта / локация',
      desc: 'Стилизованная карта, лобби или остров с коллизиями и точками спавна.',
      price: 4900, min: 3, max: 7
    },
    ui: {
      title: 'UI-кит',
      desc: 'HUD, магазин, инвентарь и меню с адаптацией под телефон.',
      price: 2900, min: 2, max: 3
    },
    script: {
      title: 'Скрипт / фикс',
      desc: 'Отдельный скрипт, доработка механики или исправление бага.',
      price: 1500, min: 1, max: 2
    }
  };

  var ADDONS = {
    rush: { title: 'Срочно, приоритет в очереди', fixed: 0, mult: 0.3, dayMult: 0.7, dayMin: 0, dayMax: 0 },
    extra: { title: 'Ещё одна механика', fixed: 2500, mult: 0, dayMult: 1, dayMin: 1, dayMax: 2 },
    loc: { title: 'Дополнительная локация', fixed: 3900, mult: 0, dayMult: 1, dayMin: 2, dayMax: 4 },
    support: { title: 'Поддержка +30 дней', fixed: 1900, mult: 0, dayMult: 1, dayMin: 0, dayMax: 0 }
  };

  var ADDON_ORDER = ['rush', 'extra', 'loc', 'support'];

  var WORKS = {
    promptchaos: {
      title: 'Промпт-Хаос',
      subtitle: 'Co-op симулятор · мобильный и десктоп',
      desc: 'Мобильная co-op игра для Roblox: игроки собирают промпт-карты, кормят ими AI-ядро, усиливают синтез в компании друзей и крадут редкие карты. Внутри — 20 баз, 5 редкостей, магазин с Game Pass и Developer Products, ежедневные задания, коллекция и оффлайн-доход с лимитом 2 часа.',
      bullets: [
        '20 баз, 5 редкостей промптов, пассивный доход и оффлайн-прогресс',
        'Кооп-синтез до 4 игроков, кража карт и ежедневные задания',
        'Магазин: улучшения, Game Pass, Developer Products, стили и коллекция',
        'Мобильный HUD: портрет и ландшафт, safe area, кнопки от 44 px',
        '17+ проверенных сценариев в Roblox Studio, серверные receipt-хуки'
      ],
      tags: ['Luau', 'DataStore', 'Кооп', 'Game Pass', 'Мобильный UI'],
      cta: 'order_game',
      images: [
        { src: 'assets/works/promptchaos-start.jpg', alt: 'Старт игры Промпт-Хаос: HUD, база, ядро и стартовый промпт' },
        { src: 'assets/works/promptchaos-rare.jpg', alt: 'Редкий дроп: баннер «Новый промпт! Кристальный страж»' },
        { src: 'assets/works/promptchaos-coop.jpg', alt: 'Кооп-эффект «Стройка ×4»: строительные блоки вокруг ядра' },
        { src: 'assets/works/promptchaos-flow.jpg', alt: 'Центр «Поток промптов» с точками сбора карт' },
        { src: 'assets/works/promptchaos-mobile.jpg', alt: 'Мобильный магазин Game Pass', tall: true }
      ]
    },
    maps: {
      title: 'Circuit Bay и Archipelago',
      subtitle: 'Стилизованные карты · 3D-рендер и .rbxlx',
      desc: 'Два больших мира в едином стилизованном стиле. Circuit Bay — город-остров с кольцевой дорогой, 12 зданиями, портом и мостами. Archipelago — архипелаг из 7 тематических островов вокруг центрального хаба: неоновый Singularity Core, ретро-техно RetroSoft, снежный, осенний, сакура и другие.',
      bullets: [
        '8 островов, 12+ уникальных зданий, дороги, мосты и порт',
        '7 тем оформления: неон, ретро-техно, снег, осень, сакура и др.',
        'Коллизии, точки спавна, вывески, освещение и атмосфера',
        'Модели и рендеры в Blender + сборка игрового мира в .rbxlx',
        'Оптимизация геометрии под мобильные устройства'
      ],
      tags: ['World Building', 'Blender', '3D-рендер', '.rbxlx', 'Оптимизация'],
      cta: 'order_map',
      images: [
        { src: 'assets/works/circuitbay.jpg', alt: 'Circuit Bay — город-остров с кольцевой дорогой и 12 зданиями, вид сверху' },
        { src: 'assets/works/islands-atlas.jpg', alt: 'Archipelago — 7 тематических островов вокруг центрального хаба' },
        { src: 'assets/works/islands-retrosoft.jpg', alt: 'Остров RetroSoft в ретро-техно стиле' },
        { src: 'assets/works/islands-core.jpg', alt: 'Остров Singularity Core в неоновом фиолетовом стиле' }
      ]
    },
    aicore: {
      title: 'AI Core Tycoon',
      subtitle: 'Тайкун · 4 уровня · 5 стадий ядра',
      desc: 'Лаборатория вокруг общего хаба: 33 шаблона оборудования и архитектуры, 19 покупок в цепочке, банк и коллектор, перегрев и охлаждение, волны вирусов, турели, исследования за IQ, ежедневные награды и Rebirth. Баланс первого цикла рассчитан примерно на 43 минуты активной игры.',
      bullets: [
        '33 шаблона оборудования, 4 уровня развития, 5 стадий AI-ядра',
        'Экономика: вычисления, банк, перегрев, охлаждение, IQ и Rebirth',
        'Волны вирусов, лучевое оружие, турели и спорная точка захвата',
        'Мобильный и десктопный HUD, настройки звука, музыки и темы',
        'Автотесты в Studio, серверная валидация покупок и ProfileService'
      ],
      tags: ['Тайкун', 'Экономика', 'DataStore', 'Rebirth', 'Автотесты'],
      cta: 'order_game',
      images: [
        { src: 'assets/works/aicore-rebirth.jpg', alt: 'AI Core Tycoon: HUD с вычислениями, банком, температурой и кнопкой «Начать Rebirth»' },
        { src: 'assets/works/aicore-hud.jpg', alt: 'AI Core Tycoon: интерфейс исследованной стадии «Сверхразум»' },
        { src: 'assets/works/aicore-mobile.jpg', alt: 'AI Core Tycoon на iPhone 13: мобильный HUD', tall: true }
      ]
    },
    skm: {
      title: 'СКМ — сайт промышленного сервиса',
      subtitle: 'Next.js · TypeScript · SEO · заявки в Telegram',
      desc: 'Коммерческий сайт для компании по монтажу вентиляции и обслуживанию чиллеров в Москве. Не только Roblox: структура услуг, SEO-страницы, формы заявки, интеграция с Telegram-ботом, политика обработки данных и снежный эффект на первом экране.',
      bullets: [
        'Next.js + TypeScript, адаптивная вёрстка и быстрая загрузка',
        'Структура услуг и SEO-страницы под запросы промышленного сервиса',
        'Заявки уходят в Telegram-бот, есть резервные каналы',
        'Собственная дизайн-система, анимации и snow-эффект',
        'Живой демо-сайт: skm-industrial-demo.vercel.app'
      ],
      tags: ['Next.js', 'TypeScript', 'SEO', 'Telegram', 'Дизайн-система'],
      cta: 'order_script',
      external: 'https://skm-industrial-demo.vercel.app/',
      images: [
        { src: 'assets/works/skm-site.jpg', alt: 'Главная страница сайта СКМ: монтаж и обслуживание вентиляции и холодоснабжения в Москве' }
      ]
    }
  };

  /* ======================================================================
     Утилиты
     ====================================================================== */

  function plural(n, one, few, many) {
    var n10 = n % 10;
    var n100 = n % 100;
    if (n10 === 1 && n100 !== 11) return one;
    if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) return few;
    return many;
  }

  function formatRub(n) {
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, '\u00A0') + '\u00A0₽';
  }

  function formatDaysRange(min, max) {
    return min + '–' + max + ' ' + plural(max, 'день', 'дня', 'дней');
  }

  function roundTo10(n) {
    return Math.round(n / 10) * 10;
  }

  /* Расчёт сметы. Та же логика продублирована в bot/catalog.py — тест сверяет результаты. */
  function calcQuote(pkgId, addons) {
    var base = PACKAGES[pkgId] || PACKAGES.game;
    var list = ADDON_ORDER.filter(function (id) { return addons.indexOf(id) !== -1; });
    var hasRush = list.indexOf('rush') !== -1;

    var price = base.price;
    var lines = [{ title: 'Пакет «' + base.title + '»', price: base.price, base: true }];

    if (hasRush) {
      var rushFee = roundTo10(base.price * 0.3);
      price += rushFee;
      lines.push({ title: 'Срочность, приоритет в очереди (+30%)', price: rushFee, addon: true });
    }

    list.forEach(function (id) {
      if (id === 'rush') return;
      var a = ADDONS[id];
      price += a.fixed;
      lines.push({ title: a.title, price: a.fixed, addon: true });
    });

    var minDays = Math.max(1, Math.ceil(base.min * (hasRush ? 0.7 : 1)));
    var maxDays = Math.max(1, Math.ceil(base.max * (hasRush ? 0.7 : 1)));
    list.forEach(function (id) {
      if (id === 'rush') return;
      minDays += ADDONS[id].dayMin;
      maxDays += ADDONS[id].dayMax;
    });
    maxDays = Math.max(minDays, maxDays);

    return {
      pkg: pkgId,
      addons: list,
      price: roundTo10(price),
      minDays: minDays,
      maxDays: maxDays,
      lines: lines,
      code: [pkgId].concat(list).join('_')
    };
  }

  /* ======================================================================
     Калькулятор
     ====================================================================== */

  function initCalculator() {
    var pkgButtons = Array.prototype.slice.call(document.querySelectorAll('.pkg-opt'));
    var addonInputs = Array.prototype.slice.call(document.querySelectorAll('.addon-opt input[data-addon]'));
    var titleEl = document.getElementById('calcTitle');
    var descEl = document.getElementById('calcDesc');
    var rowsEl = document.getElementById('sumRows');
    var priceEl = document.getElementById('sumPrice');
    var daysEl = document.getElementById('sumDays');
    var ctaEl = document.getElementById('calcCta');
    if (!pkgButtons.length || !rowsEl || !ctaEl) return;

    var state = { pkg: 'game', addons: [] };

    function render() {
      var q = calcQuote(state.pkg, state.addons);
      var base = PACKAGES[state.pkg];

      pkgButtons.forEach(function (btn) {
        btn.setAttribute('aria-pressed', btn.getAttribute('data-pkg') === state.pkg ? 'true' : 'false');
      });

      titleEl.textContent = base.title;
      descEl.textContent = base.desc;

      rowsEl.innerHTML = '';
      q.lines.forEach(function (line) {
        var row = document.createElement('div');
        row.className = 'sum-row' + (line.base ? ' sum-row--base' : '');
        var label = document.createElement('span');
        label.textContent = line.title;
        var val = document.createElement('b');
        val.textContent = formatRub(line.price);
        row.appendChild(label);
        row.appendChild(val);
        rowsEl.appendChild(row);
      });

      priceEl.textContent = formatRub(q.price);
      daysEl.textContent = formatDaysRange(q.minDays, q.maxDays);
      ctaEl.setAttribute('href', startUrl('calc_' + q.code));
    }

    pkgButtons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.pkg = btn.getAttribute('data-pkg');
        render();
      });
    });

    addonInputs.forEach(function (input) {
      input.addEventListener('change', function () {
        state.addons = ADDON_ORDER.filter(function (id) {
          var el = addonInputs.filter(function (i) { return i.getAttribute('data-addon') === id; })[0];
          return el && el.checked;
        });
        render();
      });
    });

    render();
  }

  /* ======================================================================
     Лайтбокс кейсов
     ====================================================================== */

  function initLightbox() {
    var root = document.getElementById('lightbox');
    if (!root) return;

    var imgEl = document.getElementById('lbImg');
    var titleEl = document.getElementById('lbTitle');
    var descEl = document.getElementById('lbDesc');
    var listEl = document.getElementById('lbList');
    var tagsEl = document.getElementById('lbTags');
    var counterEl = document.getElementById('lbCounter');
    var thumbsEl = document.getElementById('lbThumbs');
    var ctaEl = document.getElementById('lbCta');
    var externalEl = document.getElementById('lbExternal');
    var prevBtn = document.getElementById('lbPrev');
    var nextBtn = document.getElementById('lbNext');
    var dialog = root.querySelector('.lightbox-dialog');

    var current = null;
    var index = 0;
    var lastTrigger = null;

    function render() {
      var work = WORKS[current];
      var image = work.images[index];

      imgEl.src = image.src;
      imgEl.alt = image.alt || work.title;
      imgEl.classList.toggle('is-tall', !!image.tall);
      counterEl.textContent = String(index + 1).padStart(2, '0') + ' / ' + String(work.images.length).padStart(2, '0');

      Array.prototype.forEach.call(thumbsEl.children, function (thumb, i) {
        var active = i === index;
        thumb.classList.toggle('is-active', active);
        thumb.setAttribute('aria-current', active ? 'true' : 'false');
      });

      var showArrows = work.images.length > 1;
      prevBtn.hidden = !showArrows;
      nextBtn.hidden = !showArrows;
    }

    function open(workId, trigger) {
      if (!WORKS[workId]) return;
      current = workId;
      index = 0;
      lastTrigger = trigger || null;
      var work = WORKS[workId];

      titleEl.innerHTML = '';
      titleEl.appendChild(document.createTextNode(work.title));
      var sub = document.createElement('small');
      sub.textContent = work.subtitle;
      titleEl.appendChild(sub);

      descEl.textContent = work.desc;

      listEl.innerHTML = '';
      work.bullets.forEach(function (text) {
        var li = document.createElement('li');
        li.textContent = text;
        listEl.appendChild(li);
      });

      tagsEl.innerHTML = '';
      work.tags.forEach(function (text) {
        var tag = document.createElement('span');
        tag.textContent = text;
        tagsEl.appendChild(tag);
      });

      ctaEl.setAttribute('href', startUrl(work.cta || 'order'));
      if (work.external) {
        externalEl.hidden = false;
        externalEl.setAttribute('href', work.external);
      } else {
        externalEl.hidden = true;
        externalEl.removeAttribute('href');
      }

      thumbsEl.innerHTML = '';
      if (work.images.length > 1) {
        work.images.forEach(function (image, i) {
          var btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'lb-thumb';
          btn.setAttribute('aria-label', 'Изображение ' + (i + 1));
          var thumb = document.createElement('img');
          thumb.src = image.src;
          thumb.alt = '';
          thumb.loading = 'lazy';
          btn.appendChild(thumb);
          btn.addEventListener('click', function () {
            index = i;
            render();
          });
          thumbsEl.appendChild(btn);
        });
        thumbsEl.hidden = false;
      } else {
        thumbsEl.hidden = true;
      }

      root.hidden = false;
      root.classList.add('open');
      document.body.classList.add('no-scroll');
      render();
      root.querySelector('.lb-close').focus();
    }

    function close() {
      root.classList.remove('open');
      root.hidden = true;
      document.body.classList.remove('no-scroll');
      current = null;
      if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
    }

    function step(delta) {
      if (!current) return;
      var total = WORKS[current].images.length;
      if (total < 2) return;
      index = (index + delta + total) % total;
      render();
    }

    Array.prototype.forEach.call(document.querySelectorAll('.work-hit'), function (btn) {
      btn.addEventListener('click', function () {
        open(btn.getAttribute('data-work'), btn);
      });
    });

    Array.prototype.forEach.call(root.querySelectorAll('[data-lb-close]'), function (el) {
      el.addEventListener('click', close);
    });
    prevBtn.addEventListener('click', function () { step(-1); });
    nextBtn.addEventListener('click', function () { step(1); });

    document.addEventListener('keydown', function (event) {
      if (!root.classList.contains('open')) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        close();
      } else if (event.key === 'ArrowLeft') {
        step(-1);
      } else if (event.key === 'ArrowRight') {
        step(1);
      } else if (event.key === 'Tab' && dialog) {
        var focusable = dialog.querySelectorAll('button:not([hidden]), a[href]:not([hidden])');
        if (!focusable.length) return;
        var first = focusable[0];
        var last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    });
  }

  /* ======================================================================
     Навигация, ссылки, появление блоков
     ====================================================================== */

  function initHeader() {
    var header = document.getElementById('siteHeader');
    var burger = document.getElementById('burger');
    var links = document.getElementById('navLinks');

    function onScroll() {
      if (!header) return;
      header.classList.toggle('scrolled', window.scrollY > 12);
    }
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });

    if (!burger || !links) return;

    function setOpen(open) {
      links.classList.toggle('open', open);
      burger.setAttribute('aria-expanded', open ? 'true' : 'false');
      burger.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
    }

    burger.addEventListener('click', function () {
      setOpen(!links.classList.contains('open'));
    });

    Array.prototype.forEach.call(links.querySelectorAll('a'), function (a) {
      a.addEventListener('click', function () { setOpen(false); });
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') setOpen(false);
    });

    window.addEventListener('resize', function () {
      if (window.innerWidth > 860) setOpen(false);
    });
  }

  function initLinks() {
    Array.prototype.forEach.call(document.querySelectorAll('[data-bot-start]'), function (el) {
      el.setAttribute('href', startUrl(el.getAttribute('data-bot-start')));
    });

    var map = {
      telegramOwner: CFG.telegramOwner ? 'https://t.me/' + String(CFG.telegramOwner).replace(/^@/, '') : '',
      kworkUrl: CFG.kworkUrl,
      funpayUrl: CFG.funpayUrl,
      avitoUrl: CFG.avitoUrl,
      email: CFG.email ? 'mailto:' + CFG.email : ''
    };

    Array.prototype.forEach.call(document.querySelectorAll('[data-config-link]'), function (item) {
      var key = item.getAttribute('data-config-link');
      var url = map[key];
      var link = item.querySelector('a');
      if (url && link) {
        link.setAttribute('href', url);
        if (key === 'email') link.textContent = CFG.email;
        item.hidden = false;
      } else {
        item.hidden = true;
      }
    });
  }

  function initReveal() {
    var items = Array.prototype.slice.call(document.querySelectorAll('.reveal'));
    if (!items.length) return;

    if (!('IntersectionObserver' in window)) {
      items.forEach(function (el) { el.classList.add('in'); });
      return;
    }

    var observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add('in');
            observer.unobserve(entry.target);
          }
        });
      },
      { rootMargin: '0px 0px -8% 0px', threshold: 0.08 }
    );

    items.forEach(function (el) { observer.observe(el); });
  }

  function initMisc() {
    var year = document.getElementById('year');
    if (year) year.textContent = String(new Date().getFullYear());
  }

  function boot() {
    initHeader();
    initLinks();
    initCalculator();
    initLightbox();
    initReveal();
    initMisc();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  /* Экспорт для автотестов (в браузере просто игнорируется). */
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { calcQuote: calcQuote, formatRub: formatRub, formatDaysRange: formatDaysRange, WORKS: WORKS };
  }
})();
