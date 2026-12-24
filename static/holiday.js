(() => {
  const byId = (id) => document.getElementById(id);
  let snowEnabled = true;

  function applySnowState(enabled) {
    snowEnabled = !!enabled;
    let canvas = byId("snowCanvas");
    if (!snowEnabled) {
      if (canvas) canvas.remove();
      return;
    }
    const now = new Date();
    const month = now.getMonth();
    const isHoliday = (month === 11) || (month === 0) || (month === 1);
    if (!isHoliday) return;
    if (!canvas) ensureSnow();
  }

  function ensureSnow() {
    if (byId("snowCanvas")) return;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const canvas = document.createElement("canvas");
    canvas.id = "snowCanvas";
    document.body.appendChild(canvas);

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let w = 0, h = 0, dpr = 1;
    let mainRect = { left: 272, top: 0, width: 800, height: 700 };
    let composerRect = { left: 272, top: 650, width: 800, height: 80 };

    const SEG = 7;
    const MAX_PILE = 26;
    let pile = new Float32Array(0);
    let melt = 0;

    const makeGlowSprite = (r, g, b) => {
      const s = document.createElement("canvas");
      s.width = 32; s.height = 32;
      const c = s.getContext("2d");
      const grad = c.createRadialGradient(16, 16, 0, 16, 16, 16);
      grad.addColorStop(0, `rgba(${r},${g},${b},1)`);
      grad.addColorStop(0.35, `rgba(${r},${g},${b},0.75)`);
      grad.addColorStop(1, `rgba(${r},${g},${b},0)`);
      c.fillStyle = grad;
      c.beginPath();
      c.arc(16, 16, 16, 0, Math.PI * 2);
      c.fill();
      return s;
    };

    const whiteSprite = makeGlowSprite(245, 252, 255);
    const goldSprite = makeGlowSprite(240, 206, 132);
    const iceSprite = makeGlowSprite(180, 235, 230);

    const syncRects = () => {
      const mainEl = document.querySelector("main, .main");
      const formEl = byId("chat-form") || document.querySelector("form");
      if (mainEl) {
        const mr = mainEl.getBoundingClientRect();
        mainRect = { left: mr.left, top: mr.top, width: mr.width, height: mr.height };
      }
      if (formEl) {
        const fr = formEl.getBoundingClientRect();
        composerRect = { left: fr.left, top: fr.top, width: fr.width, height: fr.height };
        const cols = Math.max(1, Math.floor(fr.width / SEG));
        if (cols !== pile.length) {
          const next = new Float32Array(cols);
          for (let i = 0; i < cols; i++) {
            const xNorm = i / Math.max(1, cols - 1);
            const base = 7 + Math.sin(xNorm * Math.PI * 2.5) * 3.2 + Math.cos(xNorm * Math.PI * 6.3) * 1.8;
            const oldIdx = pile.length ? Math.min(pile.length - 1, Math.floor((i / cols) * pile.length)) : -1;
            next[i] = oldIdx >= 0 ? Math.max(base, pile[oldIdx]) : base;
          }
          pile = next;
        }
      }
    };

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      syncRects();
    };

    resize();
    window.addEventListener("resize", resize);

    const form = byId("chat-form") || document.querySelector("form");
    if (window.ResizeObserver && form) new ResizeObserver(syncRects).observe(form);
    const mainEl = document.querySelector("main, .main");
    if (window.ResizeObserver && mainEl) new ResizeObserver(syncRects).observe(mainEl);
    setInterval(syncRects, 400);

    window.__meltSnow = (amt = 14) => { melt = Math.min(30, melt + amt); };

    const flakes = Array.from({ length: 170 }, (_, i) => {
      const layer = i % 3;
      return {
        x: Math.random() * (w || 1400),
        y: Math.random() * (h || 900),
        layer,
        r: layer === 0 ? 1.2 + Math.random() * 1.2 : layer === 1 ? 2.2 + Math.random() * 1.8 : 3.6 + Math.random() * 2.6,
        vy: layer === 0 ? 0.4 + Math.random() * 0.5 : layer === 1 ? 0.85 + Math.random() * 0.85 : 1.45 + Math.random() * 1.3,
        drift: (Math.random() - 0.5) * 0.7,
        phase: Math.random() * Math.PI * 2,
        alpha: layer === 0 ? 0.4 : layer === 1 ? 0.72 : 0.96,
        gold: i % 19 === 0,
        ice: i % 31 === 0 && !(i % 19 === 0),
        canPile: layer >= 1,
        twinkle: 1.5 + Math.random() * 3.5,
      };
    });

    const drawLights = (t) => {
      const left = mainRect.left + 18;
      const right = mainRect.left + mainRect.width - 18;
      const topY = 12;
      const span = Math.max(120, right - left);
      const sagCount = Math.max(3, Math.round(span / 210));
      const wireColor = "rgba(215, 190, 140, 0.42)";
      const bulbColors = ["#ffd57a", "#ff6b57", "#69e0b4", "#fff3d6", "#ffbe5c"];
      let bulbIdx = 0;

      ctx.save();
      ctx.lineWidth = 1.4;
      ctx.strokeStyle = wireColor;

      for (let s = 0; s < sagCount; s++) {
        const x0 = left + (span / sagCount) * s;
        const x1 = left + (span / sagCount) * (s + 1);
        const midX = (x0 + x1) * 0.5;
        const sag = 22;

        ctx.beginPath();
        ctx.moveTo(x0, topY);
        ctx.quadraticCurveTo(midX, topY + sag, x1, topY);
        ctx.stroke();

        const bulbs = 5;
        for (let b = 1; b < bulbs; b++) {
          const u = b / bulbs;
          const inv = 1 - u;
          const bx = inv * inv * x0 + 2 * inv * u * midX + u * u * x1;
          const by = inv * inv * topY + 2 * inv * u * (topY + sag) + u * u * topY;

          ctx.beginPath();
          ctx.moveTo(bx, by);
          ctx.lineTo(bx, by + 4);
          ctx.strokeStyle = "rgba(190, 170, 130, 0.55)";
          ctx.stroke();

          const col = bulbColors[bulbIdx % bulbColors.length];
          const pulse = 0.62 + 0.38 * Math.sin(t * 2.1 + bulbIdx * 0.9);
          const glowR = 11 + pulse * 4;

          const grad = ctx.createRadialGradient(bx, by + 6, 0.5, bx, by + 6, glowR);
          grad.addColorStop(0, col);
          grad.addColorStop(0.35, col + "88");
          grad.addColorStop(1, "rgba(0,0,0,0)");

          ctx.save();
          ctx.globalAlpha = 0.75 * pulse;
          ctx.fillStyle = grad;
          ctx.beginPath();
          ctx.arc(bx, by + 6, glowR, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();

          ctx.beginPath();
          ctx.arc(bx, by + 6, 2.7, 0, Math.PI * 2);
          ctx.fillStyle = col;
          ctx.fill();

          ctx.beginPath();
          ctx.arc(bx - 0.8, by + 5.2, 0.9, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(255,255,255,0.85)";
          ctx.fill();

          bulbIdx++;
        }
      }
      ctx.restore();
    };

    const settlePile = () => {
      const n = pile.length;
      if (!n) return;
      for (let k = 0; k < 3; k++) {
        for (let i = 0; i < n; i++) {
          const l = i > 0 ? pile[i - 1] : pile[i];
          const r = i < n - 1 ? pile[i + 1] : pile[i];
          const avg = (l + r) * 0.5;
          if (pile[i] > avg + 0.6) {
            const d = (pile[i] - avg) * 0.24;
            pile[i] -= d;
            if (i > 0) pile[i - 1] += d * 0.5;
            if (i < n - 1) pile[i + 1] += d * 0.5;
          }
        }
      }
      for (let i = 0; i < Math.min(10, n); i++) {
        const taper = i / Math.min(10, n);
        pile[i] = Math.min(pile[i], 4 + taper * (MAX_PILE - 4));
        pile[n - 1 - i] = Math.min(pile[n - 1 - i], 4 + taper * (MAX_PILE - 4));
      }
      const meltRate = 0.002 + melt * 0.02;
      if (melt > 0) melt = Math.max(0, melt - 0.15);
      for (let i = 0; i < n; i++) pile[i] = Math.max(3.0, Math.min(MAX_PILE, pile[i] - meltRate));
    };

    const drawPile = () => {
      const n = pile.length;
      if (!n || composerRect.width < 80) return;
      const baseX = composerRect.left;
      const baseY = composerRect.top + 1;
      const width = composerRect.width;

      ctx.save();
      const bodyGrad = ctx.createLinearGradient(0, baseY - MAX_PILE, 0, baseY + 10);
      bodyGrad.addColorStop(0, "#ffffff");
      bodyGrad.addColorStop(0.45, "#f1f8f9");
      bodyGrad.addColorStop(0.82, "#cfe4e6");
      bodyGrad.addColorStop(1, "#9fbcc2");

      ctx.beginPath();
      ctx.moveTo(baseX - 2, baseY + 10);
      ctx.quadraticCurveTo(baseX - 4, baseY - pile[0] * 0.4, baseX + SEG * 0.5, baseY - pile[0]);
      for (let i = 0; i < n - 1; i++) {
        const x0 = baseX + i * SEG;
        const y0 = baseY - pile[i];
        const x1 = baseX + (i + 1) * SEG;
        const y1 = baseY - pile[i + 1];
        const cx = (x0 + x1) * 0.5;
        const cy = (y0 + y1) * 0.5 - 0.8;
        ctx.quadraticCurveTo(x0 + SEG * 0.5, cy, cx, cy);
        ctx.quadraticCurveTo(cx + SEG * 0.25, cy, x1, y1);
      }
      ctx.quadraticCurveTo(baseX + width + 4, baseY - pile[n - 1] * 0.4, baseX + width + 2, baseY + 10);
      ctx.closePath();
      ctx.fillStyle = bodyGrad;
      ctx.fill();
      ctx.restore();
    };

    let last = performance.now();
    let tick = 0;
    const draw = (nowTs) => {
      if (!snowEnabled || !byId("snowCanvas")) return;
      const dt = Math.min(2.5, (nowTs - last) / 16.67);
      last = nowTs;
      tick += 0.016 * dt;

      ctx.clearRect(0, 0, w, h);
      settlePile();
      drawLights(tick);

      const wind = Math.sin(tick * 0.35) * 0.55 + Math.sin(tick * 0.12) * 0.35;
      for (const f of flakes) {
        f.y += f.vy * dt;
        f.x += (Math.sin(tick + f.phase) * 0.45 + f.drift + wind * (f.layer + 1) * 0.35) * dt;

        if (f.canPile && pile.length && composerRect.width > 80 && f.x >= composerRect.left && f.x <= composerRect.left + composerRect.width) {
          const idx = Math.min(pile.length - 1, Math.max(0, Math.floor((f.x - composerRect.left) / SEG)));
          const surfaceY = composerRect.top + 1 - pile[idx];
          if (f.y + f.r >= surfaceY && f.y - f.r <= composerRect.top + 12) {
            pile[idx] = Math.min(MAX_PILE, pile[idx] + (0.5 + f.r * 0.16) * dt);
            if (idx > 0) pile[idx - 1] = Math.min(MAX_PILE, pile[idx - 1] + 0.14 * dt);
            if (idx < pile.length - 1) pile[idx + 1] = Math.min(MAX_PILE, pile[idx + 1] + 0.14 * dt);
            f.y = -14 - Math.random() * 90;
            f.x = Math.random() * w;
            continue;
          }
        }
        if (f.y > h + 14) { f.y = -14; f.x = Math.random() * w; }
        if (f.x < -16) f.x = w + 16;
        else if (f.x > w + 16) f.x = -16;

        const sprite = f.gold ? goldSprite : f.ice ? iceSprite : whiteSprite;
        const twinkle = 0.84 + 0.16 * Math.sin(tick * f.twinkle + f.phase);
        const alpha = f.alpha * twinkle;
        const drawSize = f.r * 2.8;
        ctx.globalAlpha = alpha;
        ctx.drawImage(sprite, f.x - drawSize / 2, f.y - drawSize / 2, drawSize, drawSize);
      }
      ctx.globalAlpha = 1;
      drawPile();
      requestAnimationFrame(draw);
    };
    requestAnimationFrame(draw);
  }

  function hookSnowMelt() {
    const form = byId("chat-form") || document.querySelector("form");
    if (form && !form.dataset.snowMeltHooked) {
      form.dataset.snowMeltHooked = "1";
      form.addEventListener("submit", () => {
        if (window.__meltSnow) window.__meltSnow(18);
      });
    }
  }

  window.__refreshSnow = () => applySnowState(snowEnabled);
  window.__setSnowEnabled = (enabled) => {
    snowEnabled = !!enabled;
    applySnowState(snowEnabled);
  };

  async function initHoliday() {
    try {
      const res = await fetch("/api/settings");
      const s = await res.json();
      snowEnabled = s.snow_enabled !== "0";
    } catch (_) {
      snowEnabled = true;
    }
    applySnowState(snowEnabled);
    hookSnowMelt();
  }

  if (document.readyState !== "loading") initHoliday();
  else window.addEventListener("DOMContentLoaded", initHoliday);
})();
