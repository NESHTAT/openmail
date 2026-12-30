const find = (selector) => document.querySelector(selector);
const english = document.documentElement.lang === "en";
const language = find(".language");
function keepSection() {
  language.hash = ["#features", "#news"].includes(location.hash) ? location.hash : "";
}
keepSection();
window.addEventListener("hashchange", keepSection);

async function suggestDownload() {
  const actions = find(".actions");
  const download = actions.querySelector('a[href="#install"]');
  const demo = actions.querySelector('a[href="#example"]');
  const { userAgent: ua, userAgentData: hints, maxTouchPoints } = navigator;
  const mac = /Macintosh/i.test(ua) || hints?.platform === "macOS";
  if (
    hints?.mobile ||
    /Android|iPhone|iPad|iPod|Mobile/i.test(ua) ||
    (mac && maxTouchPoints > 1)
  ) {
    actions.prepend(demo);
    demo.classList.add("cta");
    download.classList.remove("cta");
    download.textContent = english ? "Desktop app" : "Для компьютера";
    return;
  }

  if (/CrOS|FreeBSD|OpenBSD/i.test(ua)) return;
  const system = mac
    ? "macOS"
    : /Windows NT/i.test(ua)
      ? "Windows"
      : /Linux/i.test(ua)
        ? "Linux"
        : null;
  if (!system) return;
  const file = find(`.downloads [data-system="${system}"]`);
  if (!file) return;

  // Safari also reports "Intel Mac" on Apple Silicon. Only trust explicit CPU hints.
  if (
    system !== "macOS" &&
    /\b(arm\w*|aarch64|i[3-6]86|ppc\w*|riscv\w*|Win32)\b/i.test(ua)
  ) return;
  if (hints?.platform === system && hints.getHighEntropyValues) {
    try {
      const { architecture, bitness } = await hints.getHighEntropyValues([
        "architecture",
        "bitness",
      ]);
      if (
        bitness === "32" ||
        (architecture && architecture !== (mac ? "arm" : "x86"))
      ) return;
    } catch {
      // Architecture may be unavailable. Keep the requirements visible next to the button.
    }
  }
  const direct = document.createElement("a");
  direct.className = "cta";
  direct.href = file.href;
  direct.textContent = english ? `Download for ${system}` : `Скачать для ${system}`;
  direct.setAttribute("aria-describedby", "build-format");
  find("#build-format").textContent = file.querySelector("span").textContent;
  find(".build-info").hidden = false;
  download.replaceWith(direct);
}
suggestDownload();

const menu = find("#menu");
function expand(value) {
  menu.setAttribute("aria-expanded", String(value));
  find("nav").classList.toggle("open", value);
}
menu.onclick = () => expand(menu.getAttribute("aria-expanded") !== "true");
find("nav").onclick = () => expand(false);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") expand(false);
});

const reduced = matchMedia("(prefers-reduced-motion: reduce)");
// Keep the pixel grid fixed while the print rotates through it.
const bayer = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
const threshold = (x, y) => (bayer[(y % 4) * 4 + (x % 4)] + 0.5) / 16;
const clamp = (n) => Math.max(0, Math.min(1, n));
function grid(canvas, box) {
  const size = box.clientWidth < 540 ? 3 : 4;
  canvas.width = Math.max(1, Math.round(box.clientWidth / size));
  canvas.height = Math.max(1, Math.round(box.clientHeight / size));
}

function pixelRing(arc) {
  const warm = [[193, 52, 23], [255, 80, 0], [255, 146, 34], [255, 219, 120]];
  const cool = [[128, 76, 255], [56, 119, 255], [48, 211, 255], [188, 252, 255]];
  const canvas = arc.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  let pixels,
    cells = [],
    frame = 0,
    visible = false,
    last = 0,
    time = 0;
  let target = 0,
    angle = 0,
    trail = 0,
    intensity = 0,
    power = 0;
  const centerX = 0.5175,
    centerY = 1.035,
    rx = 0.325,
    ry = 0.68;
  function resize() {
    grid(canvas, arc);
    const { width, height } = canvas;
    pixels = ctx.createImageData(width, height);
    cells = [];
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) {
        const u = (x + 0.5) / width,
          v = (y + 0.5) / height;
        const dx = (u - centerX) / rx,
          dy = (centerY - v) / ry;
        const d = Math.hypot(dx, dy) - 1;
        if (Math.abs(d) > 0.54) continue;
        cells.push({
          index: 4 * (y * width + x),
          a: Math.atan2(dx, dy),
          d,
          edge: clamp(Math.min(u, 1 - u) * 14) * clamp(v * 8),
          cut: threshold(x, y),
        });
      }
    request();
  }
  function request() {
    if (visible && pixels && !frame) frame = requestAnimationFrame(draw);
  }
  function draw(now) {
    frame = 0;
    if (!visible) return;
    const dt = Math.min(64, now - last);
    last = now;
    if (!reduced.matches) time += dt / 1000;
    const ease = (ms) => (reduced.matches ? 1 : 1 - Math.exp(-dt / ms));
    angle += (target - angle) * ease(65);
    trail += (angle - trail) * ease(155);
    power += (intensity - power) * ease(intensity > power ? 75 : 210);
    if (power < 0.002 && !intensity) power = 0;
    const night = document.body.classList.contains("night");
    const ink = night ? 234 : 26;
    const palette = night ? cool : warm;
    const data = pixels.data;
    for (const { index: i, a, d, edge, cut } of cells) {
      const phase = a - (time * Math.PI) / 24;
      const offset =
        d - 0.023 * Math.sin(phase * 5) - 0.012 * Math.cos(phase * 13);
      const radius = Math.abs(offset);
      const grain =
        0.042 * Math.sin(phase * 31 + d * 19) +
        0.025 * Math.cos(phase * 17 - d * 46);
      const density = clamp((0.36 - radius + grain) / 0.25) * edge;
      let opacity = clamp((density - cut) * 16 + 0.5);
      let tint = 0,
        red = 0,
        green = 0,
        blue = 0;
      if (power && Math.abs(a - angle) < 1.5 + Math.abs(angle - trail)) {
        const head = clamp(1 - ((a - angle) / 0.7) ** 2);
        const tail = clamp(1 - ((a - trail) / 0.85) ** 2);
        const light = power * (0.75 * head * head + 0.25 * tail * tail);
        const band = Math.abs(offset - 0.034 * Math.sin(a * 16 - time * 3));
        const level = clamp(1 - band * 3.5 + (cut - 0.5) * 0.23);
        tint = clamp(light * 1.6 - cut * 0.2);
        opacity = Math.max(
          opacity,
          edge * light * clamp((0.5 - radius) * 3 - cut) * 0.83,
        );
        const shade = level > 0.88 ? 3 : level > 0.63 ? 2 : level > 0.32 ? 1 : 0;
        [red, green, blue] = palette[shade];
      }
      data[i] = ink + (red - ink) * tint;
      data[i + 1] = ink + (green - ink) * tint;
      data[i + 2] = ink + (blue - ink) * tint;
      data[i + 3] = 255 * opacity;
    }
    ctx.putImageData(pixels, 0, 0);
    arc.classList.add("ready");
    if (!reduced.matches) request();
  }
  arc.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch") return;
    const box = arc.getBoundingClientRect();
    const dx = ((e.clientX - box.left) / box.width - centerX) / rx;
    const dy = (centerY - (e.clientY - box.top) / box.height) / ry;
    intensity = clamp((0.53 - Math.abs(Math.hypot(dx, dy) - 1)) / 0.31);
    if (intensity) target = Math.atan2(dx, dy);
    if (!power) angle = trail = target;
    request();
  });
  function leave() {
    intensity = 0;
    request();
  }
  arc.addEventListener("pointerleave", leave);
  arc.addEventListener("pointercancel", leave);
  window.addEventListener("blur", leave);
  new ResizeObserver(resize).observe(arc);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) request();
    else intensity = power = 0;
  }).observe(arc);
  reduced.addEventListener("change", request);
  new MutationObserver(request).observe(document.body, {
    attributes: true,
    attributeFilter: ["class"],
  });
}
pixelRing(find(".arc"));

// Project the three prints onto a fixed grid so their pixels stay square.
function pixelPrint(box, shape) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const size = 48;
  canvas.width = canvas.height = size;
  canvas.setAttribute("aria-hidden", "true");
  let time = 0,
    last = 0,
    frame = 0,
    visible = false;
  function draw(now) {
    frame = 0;
    if (!visible) return;
    if (!reduced.matches) frame = requestAnimationFrame(draw);
    if (!reduced.matches && now - last < 1000 / 24) return;
    time += Math.min(now - last, 80) / 1000;
    last = now;
    const tilt = 0.49 + 0.16 * Math.sin(time * 1.1);
    const c = Math.cos(tilt),
      s = Math.sin(tilt);
    ctx.clearRect(0, 0, size, size);
    ctx.fillStyle = getComputedStyle(box).color;
    for (let j = 0; j < size; j++)
      for (let i = 0; i < size; i++) {
        const x = ((i + 0.5) * 2) / size - 1,
          y = ((j + 0.5) * 2) / size - 1;
        const u = c * x + s * y,
          v = c * y - s * x;
        let shade;
        if (shape === 0) {
          const height = v + 0.065 * Math.sin(time * 1.7);
          const width = u + 0.11 * height * Math.cos(time);
          if (Math.abs(height) > 0.72 || Math.abs(width) > 0.53) continue;
          shade =
            0.56 +
            0.47 * width -
            0.38 * height +
            0.14 * Math.cos(time * 2 + 5 * width);
        } else if (shape === 1) {
          const depth = 0.72 - u * u - v * v;
          if (depth < 0) continue;
          shade =
            0.42 +
            0.24 * Math.sqrt(depth) +
            0.3 * Math.sin(28 * v + 6 * depth - time * 2.7) +
            0.18 * u;
        } else {
          const z = v * (1.38 + 0.23 * Math.sin(time * 1.2));
          const radius = Math.hypot(u, z);
          const depth = 1 - ((radius - 0.61) / 0.25) ** 2;
          if (depth < 0) continue;
          shade =
            0.21 +
            0.44 * Math.sqrt(depth) +
            0.32 * Math.cos(2 * Math.atan2(z, u) - time * 1.6);
        }
        ctx.globalAlpha = clamp((shade - threshold(i, j)) * 10 + 0.5);
        ctx.fillRect(i, j, 1, 1);
      }
  }
  function refresh() {
    cancelAnimationFrame(frame);
    last = 0;
    draw(performance.now());
  }
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    refresh();
    if (visible && !canvas.isConnected) box.replaceChildren(canvas);
  }).observe(box);
  reduced.addEventListener("change", refresh);
  for (const event of [
    "pointerenter",
    "pointerleave",
    "pointerdown",
    "pointerup",
  ]) {
    box.parentElement.addEventListener(event, () => {
      if (reduced.matches) refresh();
    });
  }
  new MutationObserver(refresh).observe(document.body, {
    attributes: true,
    attributeFilter: ["class"],
  });
}
document.querySelectorAll(".cards .print").forEach(pixelPrint);

const theme = find("#theme");
function setTheme(dark) {
  document.body.classList.toggle("night", dark);
  theme.setAttribute("aria-pressed", String(dark));
}
setTheme(localStorage.getItem("siteTheme") === "night");
theme.onclick = () => {
  const dark = !document.body.classList.contains("night");
  setTheme(dark);
  localStorage.setItem("siteTheme", dark ? "night" : "day");
};
document.querySelectorAll("dialog").forEach((panel) => {
  const close = document.createElement("button");
  close.className = "close";
  close.setAttribute("aria-label", english ? "Close" : "Закрыть");
  close.onclick = () => panel.close();
  panel.prepend(close);
  panel.addEventListener("click", (event) => {
    if (event.target !== panel) return;
    const r = panel.getBoundingClientRect();
    if (
      event.clientX < r.left ||
      event.clientX > r.right ||
      event.clientY < r.top ||
      event.clientY > r.bottom
    )
      panel.close();
  });
  document.querySelectorAll(`a[href="#${panel.id}"]`).forEach((link) => {
    link.onclick = (event) => {
      event.preventDefault();
      panel.showModal();
    };
  });
  if (location.hash === "#" + panel.id) panel.showModal();
});
function reveal(element) {
  if (!reduced.matches)
    element.animate(
      [
        { opacity: 0, transform: "translateY(12px)" },
        { opacity: 1, transform: "none" },
      ],
      {
        duration: 360,
        easing: "cubic-bezier(.2,.8,.25,1)",
      },
    );
}
function tabs(selector, change) {
  const buttons = find(selector).querySelectorAll("button");
  buttons.forEach((button, index) => {
    button.onclick = () => {
      if (button.getAttribute("aria-pressed") === "true") return;
      buttons.forEach((item) =>
        item.setAttribute("aria-pressed", String(item === button)),
      );
      change(index);
    };
  });
}
const draft = find("#draft");
const done = find("#done");
const fields = ["subject", "sender", "intro", "quote", "task"].map((id) =>
  find("#" + id),
);
const letters = english ? [
  [
    "Printing invoice",
    "Ilya Levin",
    "Accounting has updated the invoice.",
    "Please send your billing details today.",
    "Send billing details today",
    "Thanks for the updated invoice, Ilya. I’ll send the billing details today.",
    false,
  ],
  [
    "Team meeting",
    "Nina Belova",
    "We’ve moved the meeting to Thursday.",
    "Please confirm by Wednesday.",
    "Confirm attendance by Wednesday",
    "Hi Nina, Thursday works for me. See you then!",
    false,
  ],
] : [
  [
    "Счёт за печать",
    "Илья Левин",
    "Бухгалтерия обновила счёт.",
    "Пришлите реквизиты сегодня.",
    "Отправить реквизиты сегодня",
    "Илья, спасибо за новый счёт. Сегодня пришлю реквизиты.",
    false,
  ],
  [
    "Встреча команды",
    "Нина Белова",
    "Встречу перенесли на четверг.",
    "Подтвердите участие до среды.",
    "Подтвердить участие до среды",
    "Нина, в четверг смогу участвовать. До встречи!",
    false,
  ],
];
letters.unshift([...fields.map((el) => el.textContent), draft.value, false]);
let current = 0;
tabs("#examples", (index) => {
  letters[current][5] = draft.value;
  letters[current][6] = done.checked;
  current = index;
  fields.forEach((field, i) => (field.textContent = letters[index][i]));
  draft.value = letters[index][5];
  done.checked = letters[index][6];
  reveal(find("#letter"));
});
const screens = find("#screens");
const preview = find("#preview");
const slides = Array.from(preview.children);
const choices = Array.from(screens.querySelectorAll("button"));
let displayed = 0;
let requested = 0;

function moveHighlight() {
  const active = choices[requested];
  if (!active.offsetWidth) return;
  screens.style.setProperty("--x", `${active.offsetLeft}px`);
  screens.style.setProperty("--y", `${active.offsetTop}px`);
  screens.style.setProperty("--w", `${active.offsetWidth}px`);
  screens.style.setProperty("--h", `${active.offsetHeight}px`);
}
const layout = new ResizeObserver(moveHighlight);
layout.observe(screens);
choices.forEach((button) => layout.observe(button));

tabs("#screens", async (index) => {
  requested = index;
  moveHighlight();
  const next = slides[index];
  const images = next.matches("img") ? [next] : [...next.querySelectorAll("img")];
  // Keep the previous frame visible on slow connections, even during rapid clicks.
  for (const image of images) image.loading = "eager";
  await Promise.allSettled(images.map((image) => image.decode()));
  if (requested !== index || displayed === index) return;
  slides[displayed].setAttribute("aria-hidden", "true");
  next.removeAttribute("aria-hidden");
  displayed = index;
});
screens.addEventListener("keydown", (event) => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
  if (!step) return;
  event.preventDefault();
  const button = choices[(requested + step + choices.length) % choices.length];
  button.focus();
  button.click();
});
function copy(button, source) {
  const original = button.textContent;
  let reset;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(source.value ?? source.textContent);
      button.textContent = english ? "Copied ✓" : "Скопировано ✓";
    } catch {
      if (source === draft) draft.select();
      else getSelection().selectAllChildren(source);
      button.textContent = english ? "Text selected. Press Ctrl+C or ⌘C" : "Текст выделен — нажмите Ctrl+C или ⌘C";
    }
    clearTimeout(reset);
    reset = setTimeout(() => (button.textContent = original), 2400);
  };
}
copy(find("#copy"), draft);
