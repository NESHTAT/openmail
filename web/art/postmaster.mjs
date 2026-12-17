// Original OpenMail title loop. Run `node art/postmaster.mjs` in web/ with
// Playwright Chromium and ffmpeg installed. No network or source footage needed.
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { writeFile } from "node:fs/promises";

function frame(time) {
  const c = document.querySelector("canvas").getContext("2d");
  const pi = Math.PI;
  const mix = (a, b, t) => a + (b - a) * t;
  function ease(t) {
    t = Math.min(1, Math.max(0, t));
    return t * t * (3 - 2 * t);
  }
  function gradient(g, colors) {
    colors.forEach((v, i) => g.addColorStop(i / (colors.length - 1), v));
    return g;
  }
  const line = (x, y, u, v, ...colors) =>
    gradient(c.createLinearGradient(x, y, u, v), colors);
  const spot = (x, y, r, ...colors) =>
    gradient(c.createRadialGradient(x, y, 0, x, y, r), colors);
  function paint(color, stroke, width = 1) {
    if (color) {
      c.fillStyle = color;
      c.fill();
    }
    if (stroke) {
      c.strokeStyle = stroke;
      c.lineWidth = width;
      c.stroke();
    }
  }
  function box(x, y, w, h, r, ...args) {
    c.beginPath();
    c.roundRect(x, y, w, h, r);
    paint(...args);
  }
  function oval(x, y, w, h, ...args) {
    c.beginPath();
    c.ellipse(x, y, w, h, 0, 0, pi * 2);
    paint(...args);
  }
  function shape(points, ...args) {
    c.beginPath();
    c.moveTo(...points[0]);
    points.slice(1).forEach((p) => c.lineTo(...p));
    paint(...args);
  }
  function layer(x, y, rot, s, draw) {
    c.save();
    c.translate(x, y);
    c.rotate(rot);
    c.scale(s, s);
    draw();
    c.restore();
  }
  function halo(x, y, w, h, color) {
    layer(x, y, 0, 1, () => {
      c.scale(w, h);
      oval(0, 0, 1, 1, spot(0, 0, 1, color, "#afdeff00"));
    });
  }
  function star(x, y, r, color) {
    const points = [];
    for (let i = 0; i < 10; i++) {
      const a = (i * pi) / 5 - pi / 2;
      const d = r * (i % 2 ? 0.49 : 1);
      points.push([x + d * Math.cos(a), y + d * Math.sin(a)]);
    }
    shape(points, color, color, 2);
  }
  function mark(side, x, y, size, color) {
    if (side > 0) star(x, y, size, color);
    else
      shape(
        [
          [x - size * 0.8, y],
          [x - size * 0.23, y + size * 0.56],
          [x + size * 0.8, y - size * 0.56],
        ],
        null,
        color,
        size * 0.32,
      );
  }
  const t = time % 4;
  const side = time < 4 ? 1 : -1;
  const phase = (a, b) => ease((t - a) / (b - a));
  const rise = phase(0, 0.92),
    sort = phase(2.28, 3.54),
    release = phase(3.21, 3.87);
  const look = side * phase(2.11, 2.95) * (1 - phase(3.38, 4));
  const active = phase(1.6, 2.03) * (1 - phase(3.52, 4));
  const tilt = Math.sin((t * pi) / 2);
  const ex = 500 + side * 337 * sort;
  const ey =
    990 -
    405 * rise +
    80 * sort -
    65 * Math.sin(sort * pi) +
    4 * tilt +
    64 * phase(3.41, 3.98);
  const scale = 1 - 0.26 * sort;
  c.setTransform(c.canvas.width / 1000, 0, 0, c.canvas.height / 850, 0, 0);
  c.lineCap = c.lineJoin = "round";
  box(0, 0, 1000, 850, 0, "#101114");
  layer(500, 380, 0, 1, () => {
    c.scale(1, 0.77);
    oval(
      0,
      0,
      500,
      500,
      spot(0, 0, 500, "#788491", "#5b6774", "#38434f", "#1b1e25", "#101114"),
    );
  });
  for (let i = 0; i < 95; i++) {
    const x = (i * 883.67) % 1000,
      y = 120 + ((i * 73.9) % 520) + 10 * Math.sin(i + (time * pi) / 4);
    oval(
      x,
      y,
      (i % 3) * 0.45 + 0.45,
      (i % 3) * 0.45 + 0.45,
      `rgba(230,242,255,${0.15 + 0.12 * Math.sin(i + (time * pi) / 2)})`,
    );
  }
  for (const s of [-1, 1]) {
    halo(500 + s * 400, 470, 220, 220, "#8cb0ca16");
    for (let i = 0; i < 3; i++) {
      const x = 500 + s * (352 + 38 * i);
      box(
        x,
        390 - i * 74,
        1.3,
        210 + i * 74,
        0,
        line(x, 390 - i * 74, x, 600, "#bedbfe00", "#daedff27", "#bedbfe00"),
      );
    }
  }
  box(
    0,
    606,
    1000,
    244,
    0,
    line(0, 606, 0, 820, "#222830", "#181b20", "#101114"),
  );
  halo(500, 625, 550, 126, "#8497ab56");
  halo(500, 677, 340, 62, "#07070bfc");
  function tray(s, front) {
    const x = 500 + s * 337;
    const hot = side === s ? active : 0;
    layer(x, 669, 0, 1, () => {
      if (!front) {
        halo(0, 70, 200, 50, "#020204fa");
        halo(0, -35, 178, 180, `rgba(173,222,255,${0.03 + hot * 0.27})`);
        box(
          -125,
          -64,
          250,
          134,
          25,
          line(-135, 0, 135, 0, "#545b62", "#13161c", "#3c4148"),
          "#88919c",
          1,
        );
        box(-115, -54, 230, 110, 18, "#0a0c10");
        for (let i = 0; i < 6; i++) {
          layer(
            2 * Math.sin(i),
            i * 11 - 42,
            Math.sin(i * 3.6) * 0.035,
            1,
            () => {
              box(
                -99,
                -35,
                198,
                86,
                6,
                line(0, -35, 0, 45, "#e1e3e5", "#949da7", "#484952"),
                "#4e525c",
                1.3,
              );
              shape(
                [
                  [-97, -32],
                  [0, 9],
                  [97, -32],
                ],
                null,
                "#505761",
                2,
              );
            },
          );
        }
      } else {
        box(
          -129,
          -13,
          258,
          94,
          20,
          line(0, -13, 0, 84, "#5f6670", "#343940", "#23272d", "#131619"),
          "#7e858d",
          1.3,
        );
        box(
          -126,
          -10,
          252,
          89,
          18,
          line(
            -126,
            0,
            126,
            0,
            "#11141a",
            "#4a5057",
            "#30343c",
            "#15181d",
            "#494f54",
          ),
        );
        box(
          -122,
          -7,
          244,
          83,
          16,
          line(0, -6, 0, 75, "#373d44", "#1c2026", "#181c21"),
        );
        box(-84, -10, 168, 2, 1, `rgba(199,237,255,${0.12 + hot * 0.88})`);
        halo(0, 30, 68, 46, `rgba(153,219,255,${hot * 0.4})`);
        mark(s, 0, 31, 16, hot > 0.3 ? "#e2f6ff" : "#c3cad2");
      }
    });
  }
  for (const s of [-1, 1]) tray(s, false);
  const ceramic = (x, y, r) =>
    spot(
      x,
      y,
      r,
      "#fff",
      "#e6ebf0",
      "#b1bac4",
      "#6b7480",
      "#363d47",
      "#b1c2d0",
    );
  // Shoulders and torso
  for (const s of [-1, 1]) {
    oval(
      500 + 119 * s,
      529,
      51,
      60,
      ceramic(487 + 119 * s, 492, 108),
      "#b9c9d6",
      1,
    );
  }
  box(365, 440, 270, 240, 100, ceramic(452, 462, 244), "#dae5ed", 1.3);
  halo(500, 457, 173, 82, "#070b13ed");
  box(
    447,
    425,
    106,
    52,
    22,
    line(446, 0, 553, 0, "#14171e", "#747f8a", "#2c3036", "#0c1015", "#434c54"),
  );
  box(474, 499, 52, 12, 6, "#393e45", "#fff8", 1);
  box(479, 502, 42, 5, 3, "#d4f4ff");
  halo(500, 504, 49, 20, "#c0f1ff77");
  // Ceramic head, articulated ear caps and curved glass screen.
  layer(
    500 + 16 * look,
    306 + 5 * tilt + 10 * phase(0.8, 1.3) * (1 - phase(1.75, 2.3)),
    0.078 * look - 0.034 * tilt,
    1,
    () => {
      for (const s of [-1, 1]) {
        layer(s * 194, -2, 0, 1, () => {
          box(
            -31,
            -49,
            62,
            107,
            27,
            line(0, -50, 0, 56, "#c4cbd3", "#171b22", "#636c75", "#14181c"),
            "#c4d2e0",
            1.6,
          );
          box(
            s * 23 - 13,
            -34,
            26,
            77,
            12,
            line(0, -34, 0, 40, "#fafcfc", "#a3acb7", "#4d5966", "#becad6"),
          );
          box(s * 24 - 3, -16, 6, 40, 3, "#171c22");
          box(s * 24 - 2, -14, 4, 36, 2, "#b7e7fa");
        });
      }
      box(
        -204,
        -146,
        408,
        292,
        118,
        line(
          0,
          -145,
          0,
          148,
          "#fff",
          "#dde3ea",
          "#8b959f",
          "#4d5560",
          "#8894a0",
        ),
        "#dee6ed",
        2,
      );
      box(-201, -144, 402, 284, 115, ceramic(-64, -115, 378));
      layer(18 * look, 6 + tilt * 3, 0, 1, () => {
        box(
          -174,
          -107,
          348,
          216,
          89,
          line(
            0,
            -107,
            0,
            109,
            "#59636d",
            "#0f151c",
            "#6b7582",
            "#dbe3eb",
            "#edf1f8",
          ),
        );
        box(-170, -103, 340, 207, 85, "#090b0f", "#1b212a", 3);
        box(
          -165,
          -98,
          330,
          197,
          82,
          line(
            0,
            -99,
            0,
            100,
            "#363d46",
            "#14181e",
            "#07090c",
            "#0b0d12",
            "#191e25",
          ),
        );
        c.save();
        c.clip();
        oval(-44, -103, 240, 69, spot(-86, -132, 248, "#edf7ff3d", "#fff0"));
        halo(-142, 10, 26, 130, "#91aec113");
        const blink =
          Math.exp(-(((t - 0.52) / 0.062) ** 2)) +
          Math.exp(-(((t - 3.68) / 0.058) ** 2));
        const h = 32 - 29 * blink;
        for (const s of [-1, 1]) {
          const x = s * 62 + 31 * look,
            y = 14 + 9 * tilt;
          halo(x, y, 56, 70, "#a4e1ff42");
          c.shadowBlur = 14;
          c.shadowColor = "#b5ecff88";
          box(
            x - 12,
            y - h,
            24,
            h * 2,
            12,
            line(0, y - h, 0, y + h, "#eefbff", "#b5e3fc"),
          );
          c.shadowBlur = 0;
        }
        c.restore();
      });
    },
  );
  const hx = mix(199, 157, rise) + 16 * sort;
  const hy = 565 + 25 * rise - 75 * Math.sin(sort * pi);
  function hand(s, front) {
    const follow = (s === side ? 1 : 0.1) * phase(2.22, 2.86) * (1 - release);
    const x = 500 + s * mix(hx, 207, release) + side * follow * 122;
    const y = mix(hy, 563, release) + follow * 29;
    layer(x, y, -s * 0.2 + follow * s * 0.38, 1, () => {
      if (!front) {
        oval(0, 0, 47, 51, ceramic(-14, -32, 88), "#c9d1db", 1);
        return;
      }
      for (let i = 0; i < 3; i++) {
        const w = i === 1 ? 52 : 45;
        const offset = s * (4 + i * 2);
        box(
          offset - w / 2,
          -31 + i * 21,
          w,
          23,
          11,
          line(0, -31 + i * 21, 0, -8 + i * 21, "#fff", "#d1d9e3", "#77838e"),
          "#5e6671",
          1,
        );
      }
    });
  }
  for (const s of [-1, 1]) hand(s, false);
  c.save();
  if (t > 3.32) {
    c.beginPath();
    c.rect(0, 0, 1000, 716);
    c.clip();
    c.globalAlpha = 1 - phase(3.52, 3.99);
  }
  layer(
    ex,
    ey,
    (1 - rise) * -0.09 + side * 0.13 * Math.sin(sort * pi),
    scale,
    () => {
      c.shadowBlur = 32;
      c.shadowColor = "#05060c81";
      c.shadowOffsetY = 16;
      box(
        -153,
        -92,
        306,
        184,
        11,
        line(0, -92, 0, 92, "#dbe1e6", "#b7c1cc", "#f0f3f5"),
      );
      c.shadowBlur = c.shadowOffsetY = 0;
      shape(
        [
          [-151, 83],
          [-16, -12],
          [16, -12],
          [151, 83],
        ],
        null,
        "#7e848d",
        2,
      );
      shape(
        [
          [-151, -81],
          [0, 29],
          [151, -81],
        ],
        null,
        "#8d949b",
        4,
      );
      shape(
        [
          [-151, -84],
          [0, 24],
          [151, -84],
        ],
        line(0, -82, 0, 30, "#fff", "#ebedf0"),
        "#f9fafb",
        3,
      );
      const scan = phase(0.93, 1.69);
      if (scan > 0 && scan < 1) {
        const y = -94 + scan * 188;
        c.globalAlpha = Math.sin(pi * scan);
        box(
          -161,
          y - 23,
          322,
          46,
          2,
          line(0, y - 23, 0, y + 23, "#27b3fb00", "#50bbedaf", "#27b3fb00"),
        );
        box(-160, y - 1.6, 320, 3.2, 2, "#fff");
        c.globalAlpha = 1;
      }
      if (active > 0)
        layer(0, 19, 0, active, () => {
          oval(0, 0, 34, 34, "#202935", "#fff", 3);
          mark(side, 0, 0, 17, "#dff6ff");
        });
    },
  );
  c.restore();
  for (const s of [-1, 1]) hand(s, true);
  for (const s of [-1, 1]) tray(s, true);
  box(0, 745, 1000, 105, 0, line(0, 745, 0, 850, "#10111400", "#101114"));
}

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.setContent('<canvas width="1400" height="1190"></canvas>');
  const render = async (t) => {
    await page.evaluate(frame, t);
    const base64 = await page.evaluate(
      () =>
        document.querySelector("canvas").toDataURL("image/png").split(",")[1],
    );
    return Buffer.from(base64, "base64");
  };
  if (process.argv.includes("--preview")) {
    for (const t of [0, 1.98, 3.1, 3.7])
      await writeFile(`../.venv/agent-${t}.png`, await render(t));
  } else {
    await page.evaluate(frame, 1.92);
    const poster = await page.evaluate(
      () =>
        document
          .querySelector("canvas")
          .toDataURL("image/webp", 0.93)
          .split(",")[1],
    );
    await writeFile("public/postmaster.webp", Buffer.from(poster, "base64"));
    const ff = spawn(
      "ffmpeg",
      [
        "-loglevel",
        "error",
        "-y",
        "-f",
        "image2pipe",
        "-framerate",
        "24",
        "-i",
        "-",
        "-an",
        "-vf",
        "scale=1000:850",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-crf",
        "17",
        "-movflags",
        "+faststart",
        "public/postmaster.mp4",
        "-an",
        "-vf",
        "scale=1000:850",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libvpx-vp9",
        "-b:v",
        "0",
        "-crf",
        "26",
        "-row-mt",
        "1",
        "-threads",
        "6",
        "-speed",
        "3",
        "public/postmaster.webm",
      ],
      { stdio: ["pipe", "inherit", "inherit"] },
    );
    for (let i = 0; i < 192; i++) {
      if (!ff.stdin.write(await render((i / 24 + 1.92) % 8)))
        await once(ff.stdin, "drain");
    }
    ff.stdin.end();
    if ((await once(ff, "exit"))[0]) throw Error("Video encoding failed");
  }
} finally {
  await browser.close();
}
