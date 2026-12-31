/* The signed-in person's own account in Settings: their photo and two-factor
   sign-in. Loaded after app.js, which provides window.tspbSettings (post, toast, hideToast). */
(function () {
  'use strict';
  var S = window.tspbSettings;
  if (!S) return;
  var NETWORK = 'Network error. Please try again.';

  /* ── Photo ───────────────────────────────────────────────────────
     Cropped to a centered square and sent as a small JPEG, so the
     original's size, format and location data never leave the browser. */
  var SIDE = 256;
  function squareJpeg(file) {
    return createImageBitmap(file).then(function (bitmap) {
      var side = Math.min(bitmap.width, bitmap.height);
      var canvas = document.createElement('canvas');
      canvas.width = canvas.height = SIDE;
      var ctx = canvas.getContext('2d');
      ctx.fillStyle = '#ffffff';   // behind a transparent picture
      ctx.fillRect(0, 0, SIDE, SIDE);
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, SIDE, SIDE);
      bitmap.close();
      return new Promise(function (resolve) { canvas.toBlob(resolve, 'image/jpeg', 0.9); });
    });
  }
  // Every copy of the person's own avatar; without a URL, back to the initial.
  function showPhoto(url) {
    document.querySelectorAll('[data-my-avatar]').forEach(function (el) {
      var img = el.querySelector('img');
      if (!url) { if (img) img.remove(); return; }
      if (!img) { img = document.createElement('img'); img.alt = ''; el.appendChild(img); }
      img.src = url;
    });
  }
  var picker = document.getElementById('photo-picker');
  if (picker) {
    var input = picker.querySelector('input[type=file]');
    var choose = picker.querySelector('[data-photo-choose]');
    var clear = picker.querySelector('[data-photo-clear]');
    choose.addEventListener('click', function () { input.click(); });
    input.addEventListener('change', function () {
      var file = input.files[0];
      if (!file) return;
      choose.classList.add('is-busy');
      squareJpeg(file).then(function (jpeg) {
        return S.post(picker.getAttribute('data-save-url'), jpeg).then(function (res) {
          if (!res.ok) { S.toast(res.j.error || 'The photo could not be saved.', 'danger'); return; }
          showPhoto(res.j.url);
          clear.hidden = false;
        }, function () { S.toast(NETWORK, 'danger'); });
      }, function () {
        S.toast("That file can't be opened as a picture.", 'danger');
      }).then(function () {
        choose.classList.remove('is-busy');
        input.value = '';   // so the same file can be chosen again
      });
    });
    clear.addEventListener('click', function () {
      S.post(picker.getAttribute('data-remove-url')).then(function (res) {
        if (!res.ok) { S.toast(res.j.error || 'The photo could not be removed.', 'danger'); return; }
        showPhoto(null);
        clear.hidden = true;
        choose.focus();
      }, function () { S.toast(NETWORK, 'danger'); });
    });
  }

  /* ── Two-factor ──────────────────────────────────────────────────
     The card's panels: off or on, then setup, the password question and
     the recovery codes. data-mfa on the card is the account's state. */
  var card = document.getElementById('mfa-card');
  if (!card) return;
  var $ = function (sel) { return card.querySelector(sel); };
  var asked = null;   // what the password is for: 'disable' or 'codes'
  function show(name) {
    card.querySelectorAll('[data-panel]').forEach(function (p) {
      p.hidden = p.getAttribute('data-panel').split(' ').indexOf(name) < 0;
    });
    card.querySelectorAll('form').forEach(function (f) { f.reset(); });
  }
  function showState() { show(card.getAttribute('data-mfa')); }
  // This card, and the person's own row in the list of users.
  function setState(state) {
    document.querySelectorAll('[data-my-mfa]').forEach(function (el) { el.setAttribute('data-mfa', state); });
  }
  function showCodes(codes) {
    var ul = $('.mfa-codes');
    ul.textContent = '';
    codes.forEach(function (c) { var li = document.createElement('li'); li.textContent = c; ul.appendChild(li); });
    $('[data-mfa-copy]').setAttribute('data-copy', codes.join('\n'));
    $('[data-codes-left]').textContent = codes.length;
    show('codes');
  }
  function send(btn, url, body, done) {
    btn.classList.add('is-busy');
    S.post(card.getAttribute(url), body).then(function (res) {
      if (res.ok) { S.hideToast(); done(res.j); }   // an earlier try's error
      else S.toast(res.j.error || 'Something went wrong. Please try again.', 'danger');
    }, function () { S.toast(NETWORK, 'danger'); }).then(function () { btn.classList.remove('is-busy'); });
  }
  $('[data-mfa-begin]').addEventListener('click', function () {
    send(this, 'data-begin-url', null, function (j) {
      $('.mfa-qr').src = j.qr;
      document.getElementById('mfa-secret').textContent = j.secret;
      show('setup');
      $('[name=code]').focus();
    });
  });
  $('[data-mfa-enable]').addEventListener('submit', function (e) {
    e.preventDefault();
    send(this.querySelector('[type=submit]'), 'data-enable-url', new FormData(this), function (j) {
      setState(j.mfa);
      showCodes(j.recovery_codes);
    });
  });
  card.querySelectorAll('[data-mfa-ask]').forEach(function (b) {
    b.addEventListener('click', function () {
      asked = b.getAttribute('data-mfa-ask');
      $('[data-mfa-prompt]').textContent = asked === 'codes'
        ? 'Your password, to replace your recovery codes' : 'Your password, to turn two-factor off';
      show('password');
      $('[name=password]').focus();
    });
  });
  $('[data-mfa-password]').addEventListener('submit', function (e) {
    e.preventDefault();
    send(this.querySelector('[type=submit]'), 'data-' + asked + '-url', new FormData(this), function (j) {
      setState(j.mfa);
      if (j.recovery_codes) showCodes(j.recovery_codes); else showState();
    });
  });
  card.querySelectorAll('[data-mfa-back]').forEach(function (b) {
    b.addEventListener('click', function () {
      $('.mfa-codes').textContent = '';
      $('[data-mfa-copy]').setAttribute('data-copy', '');
      showState();
    });
  });
})();
