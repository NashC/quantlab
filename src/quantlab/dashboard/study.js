"use strict";
// The Python report resolves decisions and ties. The chart only inspects the 5 bp paths.
const {dates, paths, window: horizon} = JSON.parse(document.getElementById("paths").textContent);
const canvas = document.getElementById("series");
const slider = document.getElementById("session");
const mark = document.getElementById("mark");
const theme = document.getElementById("theme");
const buttons = document.querySelectorAll("button[data-measure]");
const rates = new Intl.NumberFormat("en-US", {style:"percent", maximumFractionDigits:2, minimumFractionDigits:2});
const money = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD"});
const ticks = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD", notation:"compact"});
const vars = ["--accent", "--spy", "--mix", "--amber"];
const descriptions = {
  wealth: "Portfolio balances after fees at each close, in USD.",
  drawdown: "Declines from the highest net wealth so far, including pre-entry cash.",
  rolling: "Return over the previous " + horizon + " close-to-close intervals. Earlier closes lack a complete window."
};
const readouts = paths.map((path, index) => {
  const item = document.createElement("div");
  item.style.setProperty("--series", "var(" + vars[index] + ")");
  item.textContent = path.name;
  const value = document.createElement("strong");
  item.append(value);
  document.getElementById("readout").append(item);
  return value;
});
let metric = "wealth";
let offset = 0;
let left, right;
const last = dates.length - 1;

function inspect(index) {
  slider.value = index;
  mark.textContent = dates[index];
  const format = metric === "wealth" ? money : rates;
  const values = paths.map((p, i) => {
    const value = format.format(p[metric][index - offset]);
    readouts[i].textContent = value;
    return p.name + " " + value;
  });
  slider.setAttribute("aria-valuetext", dates[index] + ", " + values.join(", "));
  const fraction = (index - offset) / Math.max(1, last - offset);
  const cursor = document.getElementById("cursor");
  // Keep the cursor inside the chart while a viewport resize awaits the next canvas redraw.
  cursor.style.left = (100 * (left + fraction * (right - left)) / canvas.clientWidth) + "%";
}

function draw() {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const style = getComputedStyle(canvas);
  const values = paths.flatMap(p => p[metric]);
  const bottom = metric === "wealth" ? Math.min(...values) : Math.min(0, ...values);
  const top = Math.max(...values);
  const span = top - bottom || 1;
  const labels = Array.from({length:5}, (_, i) => {
    const x = bottom + span * i / 4;
    return metric === "wealth" ? ticks.format(x) : rates.format(x);
  });
  ctx.font = "11px system-ui";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  left = Math.ceil(Math.max(...labels.map(label => ctx.measureText(label).width))) + 10;
  right = width - 5;
  const y = value => 10 + (height - 20) * (1 - (value - bottom) / span);
  labels.forEach((label, i) => {
    const level = y(bottom + i * span / 4);
    ctx.fillStyle = style.getPropertyValue("--muted");
    ctx.fillText(label, left - 9, level);
    ctx.fillStyle = style.getPropertyValue("--grid");
    ctx.fillRect(left, level, right - left, 1);
  });
  const step = (right - left) / Math.max(1, last - offset);
  const dash = [[], [7, 3], [3, 2], [1, 2]];
  for (let i = paths.length - 1; i >= 0; i--) {
    ctx.strokeStyle = style.getPropertyValue(vars[i]);
    ctx.lineWidth = i === 0 ? 2.25 : 1.55;
    ctx.setLineDash(dash[i]);
    ctx.beginPath();
    paths[i][metric].forEach((value, j) => ctx.lineTo(left + j * step, y(value)));
    if (last === offset) ctx.lineTo(left + 3, y(paths[i][metric][0]));
    ctx.stroke();
  }
  inspect(slider.valueAsNumber);
}

function select(next) {
  metric = next;
  offset = next === "rolling" ? horizon : 0;
  slider.min = offset;
  document.querySelector(".axis span").textContent = dates[offset];
  buttons.forEach(button => button.setAttribute("aria-pressed", button.dataset.measure === next));
  document.getElementById("description").textContent = descriptions[next] +
    (last < horizon ? " Rolling returns need at least " + (horizon + 1) + " closes." : "");
  draw();
}

theme.onclick = () => {
  const dark = document.documentElement.classList.toggle("dark");
  theme.textContent = dark ? "Light" : "Dark";
  draw();
};
for (const button of buttons) {
  button.disabled = button.dataset.measure === "rolling" && last < horizon;
  button.onclick = () => select(button.dataset.measure);
}
slider.oninput = () => inspect(slider.valueAsNumber);
canvas.onpointerdown = canvas.onpointermove = event => {
  if (event.type === "pointerdown") canvas.setPointerCapture(event.pointerId);
  const relative = (event.clientX - canvas.getBoundingClientRect().left - left) / (right - left);
  const fraction = Math.max(0, Math.min(1, relative));
  inspect(offset + Math.round(fraction * (last - offset)));
};
document.querySelector(".chart").hidden = false;
slider.value = last;
select("wealth");
new ResizeObserver(draw).observe(canvas);
