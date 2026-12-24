(() => {
  const now = new Date();
  const month = now.getMonth(); // 0 = Jan, 11 = Dec

  // Show Dec 1 through end of Feb; stops Mar 1.
  const isHoliday = (month === 11) || (month === 0) || (month === 1);
  if (!isHoliday) {
    window.__holidayOverlayLoaded = true;
    return;
  }

  if (window.__holidayOverlayLoaded) return;
  window.__holidayOverlayLoaded = true;

  const byId = (id) => document.getElementById(id);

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

    // Soft glow sprites for snowflakes (avoids expensive shadowBlur per flake)
    const makeGlowSprite = (r, g, b) => {
      const s = document.createElement("canvas");
      s.width = 32;
      s.height = 32;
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
            const base =
              7 +
              Math.sin(xNorm * Math.PI * 2.5) * 3.2 +
              Math.cos(xNorm * Math.PI * 6.3) * 1.8 +
              Math.sin(xNorm * Math.PI * 11.7) * 0.9;
            const oldIdx = pile.length
              ? Math.min(pile.length - 1, Math.floor((i / cols) * pile.length))
              : -1;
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

    window.__meltSnow = (amt = 14) => {
      melt = Math.min(30, melt + amt);
    };

    // 3 depth layers of snowflakes
    const flakes = Array.from({ length: 170 }, (_, i) => {
      const layer = i % 3;
      return {
        x: Math.random() * (w || 1400),
        y: Math.random() * (h || 900),
        layer,
        r:
          layer === 0
            ? 1.2 + Math.random() * 1.2
            : layer === 1
            ? 2.2 + Math.random() * 1.8
            : 3.6 + Math.random() * 2.6,
        vy:
          layer === 0
            ? 0.4 + Math.random() * 0.5
            : layer === 1
            ? 0.85 + Math.random() * 0.85
            : 1.45 + Math.random() * 1.3,
        drift: (Math.random() - 0.5) * 0.7,
        phase: Math.random() * Math.PI * 2,
        alpha: layer === 0 ? 0.4 : layer === 1 ? 0.72 : 0.96,
        gold: i % 19 === 0,
        ice: i % 31 === 0 && !(i % 19 === 0),
        canPile: layer >= 1,
        twinkle: 1.5 + Math.random() * 3.5,
      };
    });

    // Realistic catenary string lights along top of main pane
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

        // Subtle wire shadow + wire
        ctx.beginPath();
        ctx.moveTo(x0, topY);
        ctx.quadraticCurveTo(midX, topY + sag, x1, topY);
        ctx.stroke();

        // Bulbs along quadratic curve
        const bulbs = 5;
        for (let b = 1; b < bulbs; b++) {
          const u = b / bulbs;
          const inv = 1 - u;
          const bx = inv * inv * x0 + 2 * inv * u * midX + u * u * x1;
          const by = inv * inv * topY + 2 * inv * u * (topY + sag) + u * u * topY;

          // Little cap + wire drop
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

          // Bright bulb core
          ctx.beginPath();
          ctx.arc(bx, by + 6, 2.7, 0, Math.PI * 2);
          ctx.fillStyle = col;
          ctx.fill();

          // Specular highlight
          ctx.beginPath();
          ctx.arc(bx - 0.8, by + 5.2, 0.9, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(255,255,255,0.85)";
          ctx.fill();

          bulbIdx++;
        }
      }
      ctx.restore();
    };

    // Natural settling of snow pile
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

      // Taper ends down so pile doesn't look like a cut rectangle
      for (let i = 0; i < Math.min(10, n); i++) {
        const taper = i / Math.min(10, n);
        pile[i] = Math.min(pile[i], 4 + taper * (MAX_PILE - 4));
        pile[n - 1 - i] = Math.min(pile[n - 1 - i], 4 + taper * (MAX_PILE - 4));
      }

      const meltRate = 0.002 + melt * 0.02;
      if (melt > 0) melt = Math.max(0, melt - 0.15);
      for (let i = 0; i < n; i++) {
        pile[i] = Math.max(3.0, Math.min(MAX_PILE, pile[i] - meltRate));
      }
    };

    // Layered, rounded snow mound with blue shadow, soft highlight & mini icicles
    const drawPile = () => {
      const n = pile.length;
      if (!n || composerRect.width < 80) return;

      const baseX = composerRect.left;
      const baseY = composerRect.top + 1;
      const width = composerRect.width;

      ctx.save();

      // Soft cast shadow above the mound
      const shadowGrad = ctx.createLinearGradient(0, baseY - MAX_PILE - 6, 0, baseY + 4);
      shadowGrad.addColorStop(0, "rgba(0,0,0,0)");
      shadowGrad.addColorStop(1, "rgba(0,0,0,0.38)");
      ctx.fillStyle = shadowGrad;
      ctx.fillRect(baseX - 4, baseY - MAX_PILE - 6, width + 8, MAX_PILE + 10);

      // Main snow body path (smooth curve across top)
      const buildSnowPath = (offsetY = 0) => {
        ctx.beginPath();
        ctx.moveTo(baseX - 2, baseY + 10 + offsetY);

        // Left rounded cap
        ctx.quadraticCurveTo(baseX - 4, baseY - pile[0] * 0.4 + offsetY, baseX + SEG * 0.5, baseY - pile[0] + offsetY);

        for (let i = 0; i < n - 1; i++) {
          const x0 = baseX + i * SEG;
          const y0 = baseY - pile[i] + offsetY;
          const x1 = baseX + (i + 1) * SEG;
          const y1 = baseY - pile[i + 1] + offsetY;
          const cx = (x0 + x1) * 0.5;
          const cy = (y0 + y1) * 0.5 - 0.8;
          ctx.quadraticCurveTo(x0 + SEG * 0.5, cy, cx, cy);
          ctx.quadraticCurveTo(cx + SEG * 0.25, cy, x1, y1);
        }

        // Right rounded cap
        ctx.quadraticCurveTo(baseX + width + 4, baseY - pile[n - 1] * 0.4 + offsetY, baseX + width + 2, baseY + 10 + offsetY);
        ctx.closePath();
      };

      // Body gradient: crisp white top → cool blue-grey underside
      const bodyGrad = ctx.createLinearGradient(0, baseY - MAX_PILE, 0, baseY + 10);
      bodyGrad.addColorStop(0, "#ffffff");
      bodyGrad.addColorStop(0.45, "#f1f8f9");
      bodyGrad.addColorStop(0.82, "#cfe4e6");
      bodyGrad.addColorStop(1, "#9fbcc2");

      buildSnowPath(0);
      ctx.fillStyle = bodyGrad;
      ctx.shadowColor = "rgba(185, 230, 235, 0.28)";
      ctx.shadowBlur = 10;
      ctx.shadowOffsetY = -2;
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.shadowOffsetY = 0;

      // Top rim highlight (snow catches the light)
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(baseX + 4, baseY - pile[0] + 1.5);
      for (let i = 1; i < n; i++) {
        const x = baseX + i * SEG;
        const y = baseY - pile[i] + 1.5;
        ctx.lineTo(x, y);
      }
      ctx.strokeStyle = "rgba(255, 255, 255, 0.95)";
      ctx.lineWidth = 2.2;
      ctx.stroke();
      ctx.restore();

      // Subtle blue inner contour for volume
      ctx.save();
      buildSnowPath(0);
      ctx.clip();
      const shadeGrad = ctx.createLinearGradient(0, baseY - MAX_PILE, 0, baseY + 10);
      shadeGrad.addColorStop(0, "rgba(255,255,255,0)");
      shadeGrad.addColorStop(0.65, "rgba(170, 205, 215, 0.14)");
      shadeGrad.addColorStop(1, "rgba(110, 150, 165, 0.42)");
      ctx.fillStyle = shadeGrad;
      ctx.fillRect(baseX, baseY - MAX_PILE, width, MAX_PILE + 14);
      ctx.restore();

      // Delicate icicles hanging from the snow lip
      for (let i = 6; i < n - 6; i += 7) {
        const ix = baseX + i * SEG;
        const len = 4 + ((i * 13) % 10);
        const iGrad = ctx.createLinearGradient(0, baseY + 1, 0, baseY + 1 + len);
        iGrad.addColorStop(0, "rgba(240, 252, 255, 0.85)");
        iGrad.addColorStop(1, "rgba(180, 225, 235, 0.15)");

        ctx.beginPath();
        ctx.moveTo(ix - 2.2, baseY + 1);
        ctx.lineTo(ix + 2.2, baseY + 1);
        ctx.lineTo(ix + 0.2, baseY + 1 + len);
        ctx.closePath();
        ctx.fillStyle = iGrad;
        ctx.fill();
      }

      ctx.restore();
    };

    let last = performance.now();
    let tick = 0;

    const draw = (nowTs) => {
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

        // Accumulate onto composer snow pile
        if (
          f.canPile &&
          pile.length &&
          composerRect.width > 80 &&
          f.x >= composerRect.left &&
          f.x <= composerRect.left + composerRect.width
        ) {
          const idx = Math.min(
            pile.length - 1,
            Math.max(0, Math.floor((f.x - composerRect.left) / SEG))
          );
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

        if (f.y > h + 14) {
          f.y = -14;
          f.x = Math.random() * w;
        }
        if (f.x < -16) f.x = w + 16;
        else if (f.x > w + 16) f.x = -16;

        const sprite = f.gold ? goldSprite : f.ice ? iceSprite : whiteSprite;
        const twinkle = 0.84 + 0.16 * Math.sin(tick * f.twinkle + f.phase);
        const alpha = f.alpha * twinkle;
        const drawSize = f.r * 2.8;

        ctx.globalAlpha = alpha;
        ctx.drawImage(sprite, f.x - drawSize / 2, f.y - drawSize / 2, drawSize, drawSize);

        // Tiny crisp core for large foreground flakes
        if (f.layer === 2) {
          ctx.globalAlpha = Math.min(1, alpha + 0.1);
          ctx.beginPath();
          ctx.arc(f.x, f.y, f.r * 0.42, 0, Math.PI * 2);
          ctx.fillStyle = f.gold ? "#fff4d2" : "#ffffff";
          ctx.fill();
        }
      }

      ctx.globalAlpha = 1;
      drawPile();

      requestAnimationFrame(draw);
    };

    requestAnimationFrame(draw);
  }

  function ensureBadge() {
    const header = document.querySelector("header, .topbar, .header");
    if (header && !byId("holidayBadge")) {
      const b = document.createElement("span");
      b.id = "holidayBadge";
      b.className = "holiday-banner";
      b.textContent = "Dec 1 – Mar 1 · Winter Edition";
      header.appendChild(b);
    }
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

  const start = () => {
    ensureSnow();
    ensureBadge();
    hookSnowMelt();
  };

  if (document.readyState !== "loading") start();
  else window.addEventListener("DOMContentLoaded", start);
})();
