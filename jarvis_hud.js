/* J.A.R.V.I.S. Hologram HUD Controller */
(function () {
  const overlay = document.getElementById("jarvis-hud-overlay");
  const toggleBtn = document.getElementById("jarvis-hud-toggle");
  const canvas = document.getElementById("jarvis-hud-canvas");
  const logEl = document.getElementById("jarvis-hud-log");
  const inputEl = document.getElementById("jarvis-hud-input");
  if (!overlay || !toggleBtn || !canvas) return;

  let pulseLevel = 0.25;
  let angle = 0;

  toggleBtn.addEventListener("click", () => {
    overlay.classList.toggle("hud-hidden");
    if (!overlay.classList.contains("hud-hidden")) {
      refreshHudState();
    }
  });

  function drawReactor() {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    ctx.clearRect(0, 0, w, h);

    angle += 0.03 + pulseLevel * 0.05;
    const rOuter = 24 + Math.sin(angle * 2) * (2.5 * pulseLevel);

    ctx.strokeStyle = "rgba(56, 189, 248, 0.85)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(cx, cy, rOuter, angle, angle + Math.PI * 1.45);
    ctx.stroke();

    ctx.strokeStyle = "rgba(34, 211, 238, 0.55)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(cx, cy, 16, -angle * 1.4, -angle * 1.4 + Math.PI * 1.2);
    ctx.stroke();

    ctx.fillStyle = "rgba(56, 189, 248, 0.9)";
    ctx.beginPath();
    ctx.arc(cx, cy, 5 + pulseLevel * 3, 0, Math.PI * 2);
    ctx.fill();

    requestAnimationFrame(drawReactor);
  }
  drawReactor();

  async function refreshHudState() {
    try {
      const res = await fetch("/api/jarvis/hud/state");
      if (!res.ok) return;
      const data = await res.json();
      const setTxt = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val;
      };
      setTxt("hud-proto-val", (data.protocol?.active || "standby").toUpperCase());
      setTxt("hud-radar-val", `${data.radar?.status || "CLEAR"} (${data.radar?.threat_score ?? 0})`);
      setTxt("hud-mood-val", `${data.vision?.mood || "steady"} / %${data.vision?.fatigue_score ?? 0}`);
      setTxt("hud-mem-val", `${data.memory?.episode_count ?? 0} ep`);
      pulseLevel = data.dialogue?.speaking ? 0.9 : 0.28;
    } catch (_e) {
      // silent
    }
  }

  window.jarvisHudCommand = async function (cmd) {
    const text = (cmd || (inputEl && inputEl.value) || "").trim();
    if (!text) return;
    pulseLevel = 0.85;
    try {
      const res = await fetch("/api/jarvis/hud/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command: text }),
      });
      const data = await res.json();
      if (logEl) logEl.textContent = data.voice_ack || JSON.stringify(data);
      if (inputEl && !cmd) inputEl.value = "";
      refreshHudState();
    } catch (err) {
      if (logEl) logEl.textContent = "HUD komutu gönderilemedi: " + err;
    } finally {
      setTimeout(() => { pulseLevel = 0.3; }, 800);
    }
  };

  if (inputEl) {
    inputEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter") window.jarvisHudCommand();
    });
  }

  setInterval(() => {
    if (!overlay.classList.contains("hud-hidden")) refreshHudState();
  }, 8000);
})();
