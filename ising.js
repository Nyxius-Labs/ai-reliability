(() => {
  const canvas = document.getElementById('ising');
  const ctx = canvas.getContext('2d');

  const TARGET_CELL = 22;
  const T_BG = 2.27, T_HOT = 4.0, HOT_R = 180;
  const STEPS_PER_SITE = 0.45;   // 4500 attempts per ~10k sites, per styling.md
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  let Nw = 0, Nh = 0, cellW = 0, cellH = 0, steps = 0;
  let spins = new Int8Array(0);
  const idx = (i, j) => ((i + Nw) % Nw) * Nh + ((j + Nh) % Nh);
  const at  = (i, j) => spins[idx(i, j)];

  const reseed = (w, h) => {
    Nw = w; Nh = h;
    spins = new Int8Array(Nw * Nh);
    for (let k = 0; k < spins.length; k++) spins[k] = Math.random() < 0.5 ? 1 : -1;
    steps = Math.round(Nw * Nh * STEPS_PER_SITE);
  };

  const resize = () => {
    const cssW = canvas.clientWidth, cssH = canvas.clientHeight;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = cssW * dpr;
    canvas.height = cssH * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const w = Math.max(16, Math.floor(cssW / TARGET_CELL));
    const h = Math.max(16, Math.floor(cssH / TARGET_CELL));
    if (w !== Nw || h !== Nh) reseed(w, h);
    cellW = cssW / Nw;
    cellH = cssH / Nh;
  };

  // Track the cursor on the window so the heat follows it over the text too.
  const mouse = { x: -1e4, y: -1e4, active: false };
  window.addEventListener('pointermove', e => {
    const r = canvas.getBoundingClientRect();
    mouse.x = e.clientX - r.left; mouse.y = e.clientY - r.top;
    mouse.active = mouse.x >= 0 && mouse.y >= 0 && mouse.x <= r.width && mouse.y <= r.height;
  });
  document.addEventListener('pointerleave', () => { mouse.active = false; });

  const expBg = { 4: Math.exp(-4 / T_BG), 8: Math.exp(-8 / T_BG) };

  const step = (count) => {
    for (let n = 0; n < count; n++) {
      const i = (Math.random() * Nw) | 0;
      const j = (Math.random() * Nh) | 0;
      const s = at(i, j);
      const dE = 2 * s * (at(i + 1, j) + at(i - 1, j) + at(i, j + 1) + at(i, j - 1));
      if (dE <= 0) { spins[idx(i, j)] = -s; continue; }
      let p = expBg[dE];
      if (mouse.active) {
        const dx = (i + 0.5) * cellW - mouse.x;
        const dy = (j + 0.5) * cellH - mouse.y;
        const r2 = dx * dx + dy * dy;
        if (r2 < HOT_R * HOT_R) {
          const T = T_BG + (T_HOT - T_BG) * (1 - r2 / (HOT_R * HOT_R));
          p = Math.exp(-dE / T);
        }
      }
      if (Math.random() < p) spins[idx(i, j)] = -s;
    }
  };

  const draw = () => {
    ctx.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);
    const r = Math.min(cellW, cellH) * 0.46;
    ctx.fillStyle = '#262626';   // dark gray on black
    ctx.beginPath();
    for (let i = 0; i < Nw; i++) {
      for (let j = 0; j < Nh; j++) {
        if (spins[i * Nh + j] !== 1) continue;
        const x = (i + 0.5) * cellW, y = (j + 0.5) * cellH;
        ctx.moveTo(x + r, y);
        ctx.arc(x, y, r, 0, Math.PI * 2);
      }
    }
    ctx.fill();
  };

  const loop = () => {
    if (canvas.clientWidth) { step(steps); draw(); }   // skip while hidden
    requestAnimationFrame(loop);
  };

  resize();
  window.addEventListener('resize', () => { if (!canvas.clientWidth) return; resize(); if (reduceMotion) draw(); });

  if (reduceMotion) { step(steps * 200); draw(); } else { loop(); }
})();
