(function () {
  const params = new URLSearchParams(location.search);
  const token = params.get('token') || sessionStorage.getItem('morr_dispatch') || '';
  if (params.get('token')) { sessionStorage.setItem('morr_dispatch', token); history.replaceState({}, '', '/dispatch'); }
  const H = { 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json' };
  const map = L.map('map').setView([39.8, -98.6], 4);   // the contiguous US until a pin or the base gives a better view
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
  const layer = L.layerGroup().addTo(map);
  const esc = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
  const fmtAge = s => s == null ? '' : s < 90 ? s + ' s ago' : s < 5400 ? Math.round(s / 60) + ' min ago' : (s / 3600).toFixed(1) + ' h ago';
  const LABELS = { vehicle: 'Vehicle', drivetrain: 'Drive', fwd_works: '4WD works', stuck_in: 'Stuck in', runs: 'Runs', distance_from_pavement: 'From pavement', road_in: 'Road in', people: 'People', children: 'Children/elderly', water: 'Water', exposure: 'Conditions', stuck_since: 'Since', trailer: 'Trailer', attended: 'Staying', keys: 'Keys', tried: 'Tried', callback: 'Callback', reported_by: 'Reported by', sms_consent: 'Texts OK' };
  const smsTo = (phone, body) => 'sms:' + String(phone || '').replace(/[^\d+]/g, '') + '?&body=' + encodeURIComponent(body);

  async function load() {
    const showClosed = document.getElementById('showclosed').checked;
    const r = await fetch('/api/jobs?status=' + (showClosed ? 'all' : 'open'), { headers: H });
    if (r.status === 401) { document.getElementById('cards').innerHTML = '<p class="warn">Dispatcher token missing or wrong. Open this page once as /dispatch?token=…</p>'; return; }
    const d = await r.json();
    layer.clearLayers(); const bounds = [];
    if (d.base) { L.circleMarker([d.base.lat, d.base.lon], { radius: 6, color: '#EAE2D3' }).bindPopup('Base').addTo(layer); bounds.push([d.base.lat, d.base.lon]); }
    const cards = document.getElementById('cards'); cards.innerHTML = '';
    document.getElementById('n-open').textContent = '(' + d.jobs.filter(j => j.status !== 'closed').length + ' open)';
    d.jobs.forEach(j => {
      const l = j.latest, col = j.status === 'found' ? '#6ac47a' : j.status === 'closed' ? '#777' : '#F2C230';
      if (l && j.status !== 'closed') {
        L.circle([l.lat, l.lon], { radius: Math.max(l.accuracy_m, 5), color: col, fillColor: col, fillOpacity: .12, weight: 1 }).addTo(layer);
        j.trail.forEach(t => L.circleMarker([t.lat, t.lon], { radius: 3, color: col, fillOpacity: .6, weight: 1 }).addTo(layer));
        L.circleMarker([l.lat, l.lon], { radius: 8, color: col, fillColor: col, fillOpacity: .9 }).bindPopup('<b>' + esc(j.job_ref || j.token) + '</b><br>±' + Math.round(l.accuracy_m) + ' m · ' + fmtAge(l.age_s) + '<br><a href="' + l.google_maps + '">Google Maps</a> · <a href="' + l.apple_maps + '">Apple Maps</a>').addTo(layer);
        bounds.push([l.lat, l.lon]);
      }
      const facts = Object.entries(j.facts || {}).filter(([k]) => LABELS[k]).map(([k, v]) => '<b>' + LABELS[k] + '</b> ' + esc(v === true ? 'yes' : v)).join(' · ');
      cards.insertAdjacentHTML('beforeend', `<div class="pin-card" id="card-${j.token}">
        <h3>${esc(j.job_ref || j.token)} <span class="chip">${j.status}</span> <span class="chip">${j.source === 'self' ? 'came in on the site' : 'texted link'}</span> <span class="m">${esc(j.caller_phone)}</span></h3>
        <div class="m">${esc(j.note)}</div>
        <div style="margin:6px 0"><a class="btn quiet" href="${j.sms_link}">Text the link to the caller</a> <button class="quiet" data-copy="${esc(j.link)}">Copy link</button></div>
        ${l ? `<div class="big" style="font-size:16px">${l.lat.toFixed(5)}, ${l.lon.toFixed(5)}</div>
          <div class="m">±${Math.round(l.accuracy_m)} m · fixed ${fmtAge(l.age_s)}${l.last_known ? ' · <b style="color:#e0604d">LAST KNOWN, no newer fix</b>' : ''}${l.distance_from_base_km != null ? ' · ' + l.distance_from_base_km + ' km from base' : ''} · ${j.n_fixes} fixes, ${j.n_sends} sends</div>
          <div style="margin:6px 0"><a class="btn" href="${l.google_maps}">Navigate (Google)</a> <a class="btn quiet" href="${l.apple_maps}">Apple Maps</a></div>`
          : `<div class="warn">No phone position yet.${j.described.length ? '' : ' Text the link again or ask for the coordinates by voice.'}</div>`}
        ${j.described.length ? '<div class="m"><b>In their words:</b> ' + j.described.map(esc).join(' · ') + '</div>' : ''}
        ${facts ? '<div class="m" style="margin-top:4px">' + facts + '</div>' : ''}
        ${j.photos.map(p => `<a href="${p}?token=${encodeURIComponent(token)}"><img src="${p}?token=${encodeURIComponent(token)}" alt="picture from the caller" loading="lazy" style="max-width:32%;margin-right:2%"></a>`).join('')}
        <div class="form" style="margin-top:8px">
          <div class="row"><label class="label">Driver's phone <input type="tel" id="drv-${j.token}" placeholder="+1 435 555 0100"></label><div style="display:flex;align-items:end;gap:6px"><a class="btn" id="txt-${j.token}" href="${smsTo('', j.summary)}">Text the driver</a><button class="quiet" data-copy="${esc(j.summary)}">Copy</button></div></div>
          <div class="m" style="white-space:pre-wrap">${esc(j.summary)}</div>
        </div>
        <div style="margin-top:8px"><button class="quiet" data-t="${j.token}" data-s="found">Found them</button> <button class="quiet" data-t="${j.token}" data-s="closed">Close</button> ${j.status !== 'open' ? `<button class="quiet" data-t="${j.token}" data-s="open">Reopen</button>` : ''}</div>
      </div>`);
      const drv = document.getElementById('drv-' + j.token), txt = document.getElementById('txt-' + j.token);
      drv.value = sessionStorage.getItem('morr_driver') || '';
      const upd = () => { txt.href = smsTo(drv.value, j.summary); sessionStorage.setItem('morr_driver', drv.value); };
      drv.addEventListener('input', upd); upd();
    });
    cards.querySelectorAll('button[data-t]').forEach(b => b.addEventListener('click', async () => {
      await fetch('/api/jobs/' + b.dataset.t + '/status', { method: 'POST', headers: H, body: JSON.stringify({ status: b.dataset.s }) }); load();
    }));
    cards.querySelectorAll('button[data-copy]').forEach(b => b.addEventListener('click', () => { navigator.clipboard.writeText(b.dataset.copy); b.textContent = 'Copied'; setTimeout(() => b.textContent = b.dataset.copy.length > 60 ? 'Copy' : 'Copy link', 1500); }));
    if (bounds.length) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 13 });
  }
  document.getElementById('mk').addEventListener('click', async () => {
    const r = await fetch('/api/jobs', { method: 'POST', headers: H, body: JSON.stringify({ job_ref: document.getElementById('job_ref').value, caller_phone: document.getElementById('caller_phone').value, note: document.getElementById('note').value }) });
    const j = await r.json();
    document.getElementById('mkout').innerHTML = r.ok ? '<div class="ok"><a class="btn" href="' + j.sms_link + '">Text it to ' + esc(document.getElementById('caller_phone').value || 'the caller') + '</a> <button class="quiet" id="cp">Copy the text</button><div class="m" style="margin-top:6px">' + esc(j.text) + '</div></div>' : '<div class="warn">' + esc(j.detail || 'failed') + '</div>';
    if (r.ok) document.getElementById('cp').addEventListener('click', () => navigator.clipboard.writeText(j.text));
    load();
  });
  document.getElementById('showclosed').addEventListener('change', load);
  load(); setInterval(load, 15000);
})();
