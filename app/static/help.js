/* The call for help. Position first and small, pictures one by one with retry, everything
   idempotent, works on one bar of signal. No framework, no map library on this page. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const root = $('help');
  let token = root.dataset.token || '';
  const clientId = (sessionStorage.getItem('morr_client_id') || (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2)));
  sessionStorage.setItem('morr_client_id', clientId);
  $('client_id').value = clientId;
  if (token) { sessionStorage.setItem('morr_token', token); }
  else if (sessionStorage.getItem('morr_token')) { token = sessionStorage.getItem('morr_token'); bind(token); }

  // ---------------------------------------------------------------- position (FR2, FR9)
  let fix = null, watching = false, lastSentFix = 0;
  function showFix(pos) {
    const c = pos.coords;
    fix = { lat: c.latitude, lon: c.longitude, acc: c.accuracy, at: new Date(pos.timestamp).toISOString() };
    $('coords').hidden = false;
    $('coords').textContent = c.latitude.toFixed(5) + ', ' + c.longitude.toFixed(5);
    $('acc').textContent = 'accurate to about ' + Math.round(c.accuracy) + ' m · ' + new Date(pos.timestamp).toLocaleTimeString();
    $('fixstatus').textContent = 'Position found.';
    $('lat').value = c.latitude; $('lon').value = c.longitude; $('accuracy_m').value = c.accuracy; $('fixed_at').value = fix.at;
    $('locate').textContent = 'Refresh my location';
    if (token && Date.now() - lastSentFix > 60000) sendFix();       // keeps the crew's pin fresh while the page is open
  }
  function noFix(err) {
    $('fixstatus').textContent = 'No position from the phone' + (err && err.message ? ' (' + err.message + ')' : '') + '. Turn location on and tap "Share my location", or describe where you are below.';
  }
  function locate() {
    if (!('geolocation' in navigator)) { noFix({ message: 'not supported' }); return; }
    $('fixstatus').textContent = 'Asking your phone for its position…';
    navigator.geolocation.getCurrentPosition(showFix, noFix, { enableHighAccuracy: true, timeout: 25000, maximumAge: 0 });
    if (!watching) { watching = true; navigator.geolocation.watchPosition(showFix, function () {}, { enableHighAccuracy: true, maximumAge: 5000 }); }
  }
  $('locate').addEventListener('click', locate);
  locate();

  // ---------------------------------------------------------------- pictures (FR3, NFR2)
  const pictures = [];                                              // {name, blob, status, el}
  $('photos').addEventListener('change', async function () {
    for (const file of Array.from(this.files)) {
      const item = { name: file.name, blob: null, status: 'shrinking', el: null };
      pictures.push(item); renderPreviews();
      try { item.blob = await shrink(file); item.status = token ? 'queued' : 'ready'; }
      catch (e) { item.blob = file; item.status = token ? 'queued' : 'ready'; }
      renderPreviews();
      if (token) queuePhoto(item);
    }
    this.value = '';
  });
  function shrink(file) {                                           // longest side 1600 px, JPEG 0.8
    return new Promise(function (resolve, reject) {
      const img = new Image();
      img.onload = function () {
        const max = 1600, s = Math.min(1, max / Math.max(img.width, img.height));
        const cv = document.createElement('canvas'); cv.width = Math.round(img.width * s); cv.height = Math.round(img.height * s);
        cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
        cv.toBlob(function (b) { URL.revokeObjectURL(img.src); b ? resolve(b) : reject(new Error('no blob')); }, 'image/jpeg', 0.8);
      };
      img.onerror = function () { URL.revokeObjectURL(img.src); reject(new Error('not an image')); };
      img.src = URL.createObjectURL(file);
    });
  }
  function renderPreviews() {
    const box = $('previews'); box.innerHTML = '';
    pictures.forEach(function (p, i) {
      const d = document.createElement('div'); d.className = 'preview';
      if (p.blob) { const im = document.createElement('img'); im.src = URL.createObjectURL(p.blob); im.alt = 'picture ' + (i + 1); d.appendChild(im); }
      const s = document.createElement('span'); s.className = 'mono'; s.textContent = p.status; d.appendChild(s);
      if (p.status !== 'sent' && p.status !== 'sending') { const x = document.createElement('button'); x.type = 'button'; x.className = 'quiet'; x.textContent = 'Remove'; x.addEventListener('click', function () { pictures.splice(i, 1); renderPreviews(); }); d.appendChild(x); }
      box.appendChild(d);
    });
  }

  // ---------------------------------------------------------------- sending (FR5, NFR3, NFR5)
  const queue = [];
  let busy = false;
  function post(url, fd) { return fetch(url, { method: 'POST', body: fd, headers: { 'Accept': 'application/json' } }); }
  async function withRetry(fn, label) {
    for (let attempt = 0; attempt < 6; attempt++) {
      if (!navigator.onLine) { setQueue(label + ': offline, waiting for signal'); await waitOnline(); }
      try { const r = await fn(); if (r.ok) return r; if (r.status >= 400 && r.status < 500) throw Object.assign(new Error((await r.json()).detail || r.statusText), { fatal: true }); }
      catch (e) { if (e.fatal) throw e; }
      setQueue(label + ': retrying in ' + (2 << attempt) + ' s');
      await new Promise(function (res) { setTimeout(res, (2 << attempt) * 1000); });
    }
    throw new Error(label + ' failed after retries');
  }
  function waitOnline() { return new Promise(function (res) { if (navigator.onLine) return res(); window.addEventListener('online', function h() { window.removeEventListener('online', h); res(); }); }); }
  function setQueue(t) { const q = $('queue'); if (q) q.textContent = t || ''; }
  function facts() {
    const fd = new FormData($('f'));
    fd.delete('photos');
    return fd;
  }
  async function sendFix() {
    if (!token || !fix) return;
    lastSentFix = Date.now();
    const fd = new FormData();
    fd.append('lat', fix.lat); fd.append('lon', fix.lon); fd.append('accuracy_m', fix.acc); fd.append('fixed_at', fix.at);
    try { await withRetry(function () { return post('/api/pins/' + token, fd); }, 'position'); setQueue('position updated ' + new Date().toLocaleTimeString()); }
    catch (e) { setQueue('position update failed: ' + e.message); }
  }
  function queuePhoto(item) { queue.push(item); drain(); }
  async function drain() {
    if (busy) return; busy = true;
    while (queue.length) {
      const item = queue.shift();
      if (item.status === 'sent') continue;
      item.status = 'sending'; renderPreviews();
      const fd = new FormData(); fd.append('photos', item.blob, item.name.replace(/\.[^.]+$/, '') + '.jpg');
      if (fix) { fd.append('lat', fix.lat); fd.append('lon', fix.lon); fd.append('accuracy_m', fix.acc); fd.append('fixed_at', fix.at); }
      try { await withRetry(function () { return post('/api/pins/' + token, fd); }, 'picture'); item.status = 'sent'; }
      catch (e) { item.status = 'failed: ' + e.message; }
      renderPreviews();
    }
    busy = false; setQueue('');
  }
  function bind(t) {
    token = t; sessionStorage.setItem('morr_token', t);
    $('f').action = '/api/pins/' + t;
    $('received').hidden = false; $('ref').textContent = t;
    $('send').textContent = 'Send an update';
  }
  $('f').addEventListener('submit', async function (ev) {
    ev.preventDefault();
    const fd = facts();
    if (!fd.get('lat') && !String(fd.get('described_location') || '').trim() && !pictures.length) {
      $('result').innerHTML = '<p class="warn">We need your position, a description of where you are, or a picture before sending.</p>'; return;
    }
    $('send').disabled = true; $('result').innerHTML = '<p class="status">Sending…</p>';
    try {
      if (!token) {
        const r = await withRetry(function () { return post('/api/requests', fd); }, 'request');
        const j = await r.json(); if (!j.token) throw new Error('no reference returned');
        bind(j.token); lastSentFix = Date.now();
      } else {
        await withRetry(function () { return post('/api/pins/' + token, fd); }, 'update');
      }
      $('result').innerHTML = '<p class="ok">Sent. The crew has your position and details.' + (pictures.length ? ' Pictures are going up one by one below.' : '') + '</p>';
      pictures.forEach(function (p) { if (p.status === 'ready' || p.status === 'queued' || p.status.indexOf('failed') === 0) { p.status = 'queued'; queuePhoto(p); } });
    } catch (e) {
      $('result').innerHTML = '<p class="warn">Could not send (' + e.message + '). If you have any signal, try again. If not, read your coordinates over the phone.</p>';
    }
    $('send').disabled = false;
  });
  window.addEventListener('online', function () { if (token) { sendFix(); drain(); } });
})();
