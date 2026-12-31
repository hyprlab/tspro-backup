/* TS Pro Backup console behavior: light or dark, the phone drawer,
   toasts, click-to-copy, confirmations, dialogs and the Settings window.
   Plain script, no build step; loaded at the end of <body>. */
(function () {
  'use strict';
  var root = document.documentElement;
  var THEME_KEY = 'tspb-theme';

  /* ── Light or dark ───────────────────────────────────────────────
     The choice (system, light or dark) is kept per browser. The head
     script in base.html applies it before the first paint; this keeps
     it in step afterwards. */
  var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function getPref() {
    var p = null;
    try { p = localStorage.getItem(THEME_KEY); } catch (e) {}
    return (p === 'light' || p === 'dark') ? p : 'system';
  }
  function applyTheme(pref) {
    var dark = pref === 'dark' || (pref === 'system' && mq && mq.matches);
    root.setAttribute('data-theme', dark ? 'dark' : 'light');
    document.querySelectorAll('[data-theme-pref-value]').forEach(function (b) {
      b.setAttribute('aria-checked', b.getAttribute('data-theme-pref-value') === pref ? 'true' : 'false');
    });
    document.querySelectorAll('.cf-turnstile').forEach(function (t) { t.setAttribute('data-theme', dark ? 'dark' : 'light'); });
  }
  function setPref(pref) {
    try { pref === 'system' ? localStorage.removeItem(THEME_KEY) : localStorage.setItem(THEME_KEY, pref); } catch (e) {}
    root.classList.add('no-transitions');
    applyTheme(pref);
    requestAnimationFrame(function () { requestAnimationFrame(function () { root.classList.remove('no-transitions'); }); });
  }
  applyTheme(getPref());
  if (mq) {
    var onScheme = function () { if (getPref() === 'system') applyTheme('system'); };
    mq.addEventListener ? mq.addEventListener('change', onScheme) : mq.addListener(onScheme);
  }
  document.addEventListener('click', function (e) {
    var t = e.target.closest('[data-theme-toggle]');
    if (t) { setPref(root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark'); return; }
    var v = e.target.closest('[data-theme-pref-value]');
    if (v) setPref(v.getAttribute('data-theme-pref-value'));
  });

  /* ── Phone drawer ────────────────────────────────────────────── */
  var menuBtn = document.getElementById('menu-toggle');
  function setNav(open) {
    document.body.classList.toggle('nav-open', open);
    if (menuBtn) menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  if (menuBtn) menuBtn.addEventListener('click', function () { setNav(!document.body.classList.contains('nav-open')); });
  var scrim = document.querySelector('.sidebar-scrim');
  if (scrim) scrim.addEventListener('click', function () { setNav(false); });

  /* ── Toasts ──────────────────────────────────────────────────────
     Successes and notes leave on their own; problems stay until closed. */
  function dismiss(el) {
    if (!el || el.classList.contains('flash-hide')) return;
    el.classList.add('flash-hide');
    setTimeout(function () { el.remove(); }, 260);
  }
  document.querySelectorAll('.flashes .flash').forEach(function (f) {
    var c = f.querySelector('.flash-close');
    if (c) c.addEventListener('click', function () { dismiss(f); });
    if (f.classList.contains('flash-success') || f.classList.contains('flash-info')) {
      setTimeout(function () { dismiss(f); }, 6000);
    }
  });

  /* ── Copy ────────────────────────────────────────────────────────
     navigator.clipboard exists only in a secure context (HTTPS or
     localhost); over plain-HTTP LAN access fall back to a hidden
     textarea and execCommand('copy'). */
  function legacyCopy(text) {
    return new Promise(function (resolve, reject) {
      var ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', '');
      ta.style.position = 'fixed'; ta.style.top = '-9999px';
      document.body.appendChild(ta); ta.focus(); ta.select();
      ta.setSelectionRange(0, ta.value.length);
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      ok ? resolve() : reject(new Error('copy failed'));
    });
  }
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(function () { return legacyCopy(text); });
    }
    return legacyCopy(text);
  }
  function flashCopied(el, ok) {
    var label = el.querySelector('[data-copy-label]');
    var tipped = el.hasAttribute('data-tip');
    var before = label ? label.textContent : el.getAttribute('data-tip');
    var msg = ok ? 'Copied' : 'Press Ctrl+C';
    if (label) label.textContent = msg; else if (tipped) el.setAttribute('data-tip', msg);
    el.classList.toggle('is-copied', ok);
    clearTimeout(el._copyT);
    el._copyT = setTimeout(function () {
      if (label) label.textContent = before; else if (tipped) el.setAttribute('data-tip', before);
      el.classList.remove('is-copied');
    }, 1600);
  }
  document.addEventListener('click', function (e) {
    var el = e.target.closest('[data-copy], [data-copy-target]');
    if (!el) return;
    e.preventDefault();
    var text = el.getAttribute('data-copy');
    if (text === null) {
      var src = document.getElementById(el.getAttribute('data-copy-target'));
      text = src ? src.textContent.trim() : '';
    }
    copyText(text).then(function () { flashCopied(el, true); }, function () { flashCopied(el, false); });
  });

  /* ── Confirmations and busy buttons ──────────────────────────── */
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (form.classList.contains('ajax-form')) return;
    var msg = form.getAttribute('data-confirm');
    if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
    var btn = e.submitter || form.querySelector('button[type=submit]');
    if (btn && !btn.hasAttribute('data-no-busy')) {
      setTimeout(function () { btn.classList.add('is-busy'); btn.setAttribute('aria-busy', 'true'); }, 0);
    }
  });
  // Back/forward cache: a restored page must not keep a spinning button.
  window.addEventListener('pageshow', function () {
    document.querySelectorAll('.btn.is-busy').forEach(function (b) { b.classList.remove('is-busy'); b.removeAttribute('aria-busy'); });
  });

  /* ── Dialogs ─────────────────────────────────────────────────────
     A .modal opens with .is-open. [data-close] closes; so do Escape and
     a click on the backdrop. A dialog marked data-remove-on-close (the
     one-time secret reveal) is taken out of the page when it closes. */
  var lastFocus = null;
  function openModal(m) {
    if (!m) return;
    lastFocus = document.activeElement;
    m.classList.add('is-open'); m.setAttribute('aria-hidden', 'false');
    document.body.classList.add('modal-open');
    setNav(false);
    var f = m.querySelector('[data-autofocus]') || m.querySelector('.modal-panel');
    if (f) { if (!f.hasAttribute('tabindex') && f.classList.contains('modal-panel')) f.setAttribute('tabindex', '-1'); f.focus({ preventScroll: true }); }
  }
  function closeModal(m) {
    if (!m) return;
    m.classList.remove('is-open'); m.setAttribute('aria-hidden', 'true');
    if (!document.querySelector('.modal.is-open')) document.body.classList.remove('modal-open');
    if (m.hasAttribute('data-remove-on-close')) setTimeout(function () { m.remove(); }, 200);
    if (m._onClose) m._onClose();
    if (lastFocus && lastFocus.focus) lastFocus.focus({ preventScroll: true });
  }
  window.tspbModal = { open: openModal, close: closeModal };
  document.addEventListener('click', function (e) {
    var o = e.target.closest('[data-open-modal]');
    if (o) { e.preventDefault(); openModal(document.getElementById(o.getAttribute('data-open-modal'))); return; }
    var c = e.target.closest('[data-close]');
    if (c) { closeModal(c.closest('.modal')); return; }
    if (e.target.classList && e.target.classList.contains('modal-backdrop')) closeModal(e.target.closest('.modal'));
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    var open = document.querySelectorAll('.modal.is-open');
    if (open.length) { closeModal(open[open.length - 1]); return; }
    if (document.body.classList.contains('nav-open')) setNav(false);
  });
  document.querySelectorAll('.modal.is-open').forEach(function (m) {
    document.body.classList.add('modal-open');
    var f = m.querySelector('[data-autofocus]'); if (f) f.focus({ preventScroll: true });
  });

  /* ── Settings ────────────────────────────────────────────────── */
  var sm = document.getElementById('settings-modal');
  if (!sm) return;
  var title = sm.querySelector('.settings-pane-title');
  var toast = sm.querySelector('.settings-toast');
  var toastT;
  function showToast(text, kind) {
    toast.textContent = text;
    toast.className = 'settings-toast flash-' + (kind || 'success') + ' is-shown';
    clearTimeout(toastT);
    toastT = setTimeout(function () { toast.classList.remove('is-shown'); }, kind === 'danger' ? 6000 : 3200);
  }
  function selectTab(key, showPane) {
    var tab = sm.querySelector('.settings-tab[data-tab="' + key + '"]');
    if (!tab) return;
    sm.querySelectorAll('.settings-tab').forEach(function (t) {
      var on = t === tab;
      t.classList.toggle('is-active', on); t.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    sm.querySelectorAll('.settings-pane').forEach(function (p) { p.classList.toggle('is-active', p.getAttribute('data-pane') === key); });
    if (title) title.textContent = tab.querySelector('.settings-tab-label').textContent;
    var body = sm.querySelector('.settings-body'); if (body) body.scrollTop = 0;
    sm.classList.toggle('is-pane', !!showPane);
  }
  sm.querySelectorAll('.settings-tab').forEach(function (t) {
    t.addEventListener('click', function () { selectTab(t.getAttribute('data-tab'), true); });
  });
  var back = sm.querySelector('.settings-back');
  if (back) back.addEventListener('click', function () { sm.classList.remove('is-pane'); });
  document.addEventListener('click', function (e) {
    var o = e.target.closest('[data-open-settings]');
    if (!o) return;
    e.preventDefault();
    var tab = o.getAttribute('data-open-settings');
    if (tab) selectTab(tab, true); else sm.classList.remove('is-pane');
    openModal(sm);
  });

  var csrf = (sm.querySelector('input[name=csrf_token]') || {}).value || '';
  function postForm(url, body) {
    return fetch(url, { method: 'POST', body: body, credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch', 'X-CSRFToken': csrf } })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok && j.ok, j: j }; });
      });
  }
  function hideToast() { toast.classList.remove('is-shown'); }
  window.tspbSettings = { post: postForm, toast: showToast, hideToast: hideToast };
  sm.querySelectorAll('.ajax-form').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var btn = e.submitter || form.querySelector('button[type=submit]');
      if (btn) btn.classList.add('is-busy');
      postForm(form.getAttribute('data-endpoint'), new FormData(form)).then(function (res) {
        if (res.ok) {
          showToast(res.j.message || 'Saved', 'success');
          if (form.hasAttribute('data-reset')) form.reset();
          if (res.j.row && list) { list.insertAdjacentHTML('beforeend', res.j.row); countUsers(); }
        } else {
          showToast((res.j && res.j.error) || 'Something went wrong. Please try again.', 'danger');
        }
      }).catch(function () {
        showToast('Network error. Please try again.', 'danger');
      }).then(function () { if (btn) btn.classList.remove('is-busy'); });
    });
  });

  var list = document.getElementById('user-list');
  function countUsers() {
    var n = document.getElementById('user-count'); if (n) n.textContent = list.children.length + ' total';
  }
  if (list) {
    // Require two-factor of an account, or clear it. The row shows the result.
    list.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-mfa-action]');
      if (!btn) return;
      var ask = btn.getAttribute('data-ask');
      if (ask && !window.confirm(ask)) return;
      var fd = new FormData(); fd.append('action', btn.getAttribute('data-mfa-action'));
      postForm(btn.parentNode.getAttribute('data-mfa-url'), fd).then(function (res) {
        if (res.ok) btn.closest('.user-row').setAttribute('data-mfa', res.j.mfa);
        else showToast((res.j && res.j.error) || 'Two-factor could not be changed.', 'danger');
      }).catch(function () { showToast('Network error. Please try again.', 'danger'); });
    });
    list.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-del-user]');
      if (!btn) return;
      if (!window.confirm('Delete this user? They will no longer be able to sign in.')) return;
      var id = btn.getAttribute('data-del-user');
      postForm(list.getAttribute('data-delete-url').replace('/0/', '/' + id + '/')).then(function (res) {
        if (res.ok) {
          var row = list.querySelector('[data-user-id="' + id + '"]'); if (row) row.remove();
          countUsers();
          showToast(res.j.message || 'User deleted', 'success');
        } else {
          showToast((res.j && res.j.error) || 'Could not delete the user.', 'danger');
        }
      }).catch(function () { showToast('Network error. Please try again.', 'danger'); });
    });
  }
})();
