import { BOARD_PRESETS } from "./flagship-data.js";
import { icon } from "./icons.js";

// Small-angle displacement, x(0) = amplitude and x'(0) = 0.
// Fixed natural angular frequency makes the damping ratio the only shape control.
export function displacement(t, ratio, amplitude) {
  const u = 3.2 * t;
  if (ratio === 1) return amplitude * (1 + u) * Math.exp(-u);
  if (ratio < 1) {
    const v = Math.sqrt(1 - ratio ** 2);
    return amplitude * Math.exp(-ratio * u) * (Math.cos(v * u) + ratio / v * Math.sin(v * u));
  }
  const v = Math.sqrt(ratio ** 2 - 1);
  return amplitude * ((ratio + v) * Math.exp((v - ratio) * u) + (v - ratio) * Math.exp((-ratio - v) * u)) / (2 * v);
}

const fmt = n => n.toFixed(2);
const range = (id, label, min, max, value) => `
  <label class="fs-slider-item" for="${id}Slider">
    <span>${label}</span><output id="${id}Readout" for="${id}Slider">${fmt(value)}</output>
    <input type="range" id="${id}Slider" min="${min}" max="${max}" step="0.05" value="${value}" />
  </label>`;

export function mountDampingLab(stage, state, {speak, enter}) {
  stage.innerHTML = `<div class="fs-board-shell">
    <div class="station-heading">
      <h2>摆锤怎样停下来？</h2>
      <div class="fs-seg-group" role="group" aria-label="阻尼预设">
        ${BOARD_PRESETS.map(p => `<button type="button" data-board-preset="${p.id}">${p.label}</button>`).join("")}
      </div>
    </div>
    <div class="damping-desk">
      <div class="fs-board-canvas-card">
        <div class="scope-meta"><strong>位移随时间的变化</strong><span>目标带 ±0.10</span></div>
        <canvas id="dampingCanvas" role="img" aria-label="摆锤位移与时间的关系" aria-describedby="boardVerdict"></canvas>
      </div>
      <div class="fs-board-controls">
        ${range("lambda","阻尼比 ζ",0.1,2.6,state.lambda)}
        ${range("amp","初始振幅 A",0.4,1.4,state.amp)}
        <button type="button" id="swingAgain">${icon("again",16)} 重新放摆</button>
      </div>
    </div>
    <div class="fs-board-footer">
      <p id="boardVerdict" role="status"></p>
      <button type="button" class="primary-action-btn" id="boardToWorldBtn">去控温实验室 ${icon("forward")}</button>
    </div>
  </div>`;
  const canvas = stage.querySelector("#dampingCanvas");
  const ctx = canvas.getContext("2d");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let w, h, start, frame, cursor = null, disposed = false;
  const duration = 6;
  const x0 = 44, y0 = 25;
  const valueAt = t => displacement(t, state.lambda, state.amp);
  const text = (s,x,y,color="#50686e",align="left",size=12) => {
    ctx.fillStyle = color;
    ctx.font = `${size}px "Noto Sans SC", system-ui, sans-serif`;
    ctx.textAlign = align;
    ctx.textBaseline = "middle";
    ctx.fillText(s,x,y);
  };
  const line = (x,y,x2,y2,color,weight=1) => {
    ctx.beginPath();
    ctx.moveTo(x,y);
    ctx.lineTo(x2,y2);
    ctx.strokeStyle = color;
    ctx.lineWidth = weight;
    ctx.stroke();
  };
  const dot = (x,y,r,color) => {
    ctx.beginPath();
    ctx.arc(x,y,r,0,Math.PI*2);
    ctx.fillStyle = color;
    ctx.fill();
  };
  const draw = now => {
    if (disposed || !w || !h) return;
    const pw = w - x0 - 18;
    const ph = h - y0 - 34;
    const mid = y0 + ph/2;
    const scale = ph / 3;
    const px = t => x0 + t / duration * pw;
    const py = v => mid - scale * v;
    const t = cursor ?? Math.min(duration, Math.max(0,(now-start)/1000));
    const value = valueAt(t);
    ctx.clearRect(0,0,w,h);
    for(let i = 0; i <= 12; i++) {
      const x = px(i / 2);
      line(x,y0,x,y0+ph, i%2 ? "#2148520d" : "#2148521b");
      if(i%2 === 0) text(i===12 ? "6 s" : String(i / 2),x,h-14,"#50686e","center");
    }
    for(let i=-3;i<=3;i++) {
      const y = py(i/2);
      line(x0,y,w-18,y, i===0 ? "#1480789c" : "#21485220");
      if (h>240 || i%2 === 0) text(String(i/2),x0-12,y,"#50686e","right");
    }
    ctx.fillStyle = "#15897e1a";
    ctx.fillRect(x0,py(.1),pw,scale*.2);
    ctx.setLineDash([4,5]);
    for (const v of [-.1,.1]) line(x0,py(v),w-18,py(v),"#1480787d");
    ctx.setLineDash([]);
    const path = new Path2D();
    for(let i=0;i<=pw;i+=1) {
      const y = py(valueAt(duration*i/pw));
      if(i) path.lineTo(x0+i,y);
      else path.moveTo(x0,y);
    }
    const wash = new Path2D(path);
    wash.lineTo(w-18,mid);
    wash.lineTo(x0,mid);
    wash.closePath();
    const tint = ctx.createLinearGradient(0,y0,0,y0+ph);
    tint.addColorStop(0,"#d08c344a");
    tint.addColorStop(.5,"#db9a450a");
    tint.addColorStop(1,"#cd633429");
    ctx.fillStyle = tint;
    ctx.fill(wash);
    ctx.lineWidth = w>600 ? 2.75 : 2;
    ctx.strokeStyle = "#ac5b19";
    ctx.shadowColor = "#bd6b1e30";
    ctx.shadowBlur = 3;
    ctx.stroke(path);
    ctx.shadowBlur = 0;
    const x = px(t), y = py(value);
    line(x,y0,x,y0+ph,"#32585845");
    dot(x,y,11,"#c88b4044");
    dot(x,y,5,"#984d17");
    dot(x,y,2,"#fffaf0");
    const label = `${fmt(t)} s    ${value>0.004?"+":""}${fmt(Math.abs(value)<.005?0:value)}`;
    const labelX = Math.max(x0+52, Math.min(w-70,x));
    text(label,labelX,12,"#7c4810","center",13);

    // A bob on the same time base as the plotted displacement.
    if (w >= 550 && h >= 244) {
      const anchor = w-100, len = Math.min((mid-52)*.75,112);
      const angle = .45*value;
      const bobX = anchor + len * Math.sin(angle);
      const bobY = y0 + len * Math.cos(angle);
      ctx.beginPath();
      ctx.arc(anchor,y0,len,Math.PI/2-.71,Math.PI/2+.71);
      ctx.strokeStyle = "#ad701885";
      ctx.lineWidth = 1;
      ctx.stroke();
      line(anchor,y0,bobX,bobY,"#955a1d",1.5);
      dot(anchor,y0,3,"#825a22");
      const ball = ctx.createRadialGradient(bobX-4,bobY-5,.2,bobX,bobY,12);
      ball.addColorStop(0,"#fffce9");
      ball.addColorStop(.32,"#ffcc77");
      ball.addColorStop(.8,"#96501f");
      ball.addColorStop(1,"#f4ab53");
      dot(bobX,bobY,11,ball);
    }
    if (t < duration && cursor === null) frame = requestAnimationFrame(draw);
  };
  const play = (animate=false) => {
    cancelAnimationFrame(frame);
    cursor = null;
    start = performance.now() - (animate ? 0 : duration*1000);
    draw(performance.now());
  };
  const resize = () => {
    const box = canvas.getBoundingClientRect();
    w = Math.round(box.width);
    h = Math.round(box.height);
    const dpr = Math.min(2,devicePixelRatio || 1);
    canvas.width = Math.round(w*dpr);
    canvas.height = Math.round(h*dpr);
    ctx.setTransform(dpr,0,0,dpr,0,0);
    cancelAnimationFrame(frame);
    draw(performance.now());
  };
  const observer = new ResizeObserver(resize);
  const sliders = ["lambda","amp"];
  let explanation;
  const setValues = () => {
    sliders.forEach(k => {
      const input = stage.querySelector("#"+k+"Slider");
      input.value = state[k];
      input.style.setProperty("--ratio", `${(input.value-input.min)/(input.max-input.min)*100}%`);
      stage.querySelector("#"+k+"Readout").value = fmt(state[k]);
    });
    const preset = BOARD_PRESETS.find(p=>p.lambda===state.lambda);
    stage.querySelectorAll("[data-board-preset]").forEach(btn => {
      btn.setAttribute("aria-pressed", String(btn.dataset.boardPreset === preset?.id));
    });
    const [tag,description] = state.lambda < 1
      ? ["欠阻尼","摆锤越过中线，振幅逐渐减小。"]
      : state.lambda > 1
        ? ["过阻尼","摆锤不再越过中线，回到中点却更慢。"]
        : ["临界阻尼","从静止释放，最快靠近中线且不越过它。"];
    explanation = `阻尼比为 ${fmt(state.lambda)}，${tag}。${description}`;
    stage.querySelector("#boardVerdict").innerHTML = `<strong>${tag}</strong>${description}`;
    play(!reduced.matches);
  };
  sliders.forEach(key => {
    const slider = stage.querySelector("#"+key+"Slider");
    slider.oninput = e => {
      state[key] = Number(e.target.value);
      state.boardInteracted = true;
      setValues();
    };
    // A drag can cross several regimes. Narrate the settled choice only.
    slider.onchange = () => {
      if (key === "lambda") speak(explanation);
    };
  });
  canvas.onpointermove = e => {
    if (e.pointerType==="touch" && !e.buttons) return;
    cancelAnimationFrame(frame);
    cursor = Math.min(duration, Math.max(0,(e.offsetX-x0)/(w-x0-18)*duration));
    draw(performance.now());
  };
  canvas.onpointerleave = () => { cursor=null; draw(performance.now()); };
  stage.querySelectorAll("[data-board-preset]").forEach(btn => {
    btn.onclick = () => {
      const preset = BOARD_PRESETS.find(p=>p.id===btn.dataset.boardPreset);
      state.lambda = preset.lambda;
      state.boardInteracted = true;
      setValues();
      speak(preset.speech);
    };
  });
  stage.querySelector("#swingAgain").onclick = () => play(true);
  stage.querySelector("#boardToWorldBtn").onclick = enter;
  setValues();
  observer.observe(canvas);
  return () => {
    disposed = true;
    observer.disconnect();
    cancelAnimationFrame(frame);
  };
}
