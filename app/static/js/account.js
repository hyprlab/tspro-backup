/* The signed-in person's own account in Settings: their photo. Loaded after
   app.js, which provides window.tspbSettings (post and toast). */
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
})();
