const {
  app,
  BrowserWindow,
  Menu,
  dialog,
  shell,
  powerMonitor,
} = require("electron");
const { spawn } = require("node:child_process");
const path = require("node:path");
const readline = require("node:readline");

const check = process.argv.includes("--check-window");
const checkPassword = check && process.env.OPENMAIL_CHECK_PASSWORD;
if (check) delete process.env.OPENMAIL_CHECK_PASSWORD;
const origin = `http://localhost:${check ? 18188 : 18082}`;
let window, engine, timeout;
let closing = false;
let result = 0;

function stop(code) {
  if (closing) return;
  closing = true;
  result = code;
  clearTimeout(timeout);
  if (!engine || !engine.pid || engine.exitCode !== null) return app.exit(code);
  engine.stdin.end();
  timeout = setTimeout(() => {
    engine.kill();
    app.exit(1);
  }, 15000);
}

function fail() {
  if (closing) return;
  if (!check) {
    dialog.showErrorBox(
      "OpenMail",
      "Не удалось запустить почту. Проверьте, не запущена ли другая версия OpenMail, и доступна ли папка данных.",
    );
  }
  stop(1);
}

async function openWindow() {
  window = new BrowserWindow({
    width: 1200,
    height: 790,
    minWidth: 420,
    minHeight: 480,
    title: "OpenMail",
    icon: path.join(__dirname, "icon.png"),
    show: false,
    webPreferences: {
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      devTools: false,
      partition: "persist:openmail",
    },
  });
  const contents = window.webContents;
  let saving = false;
  let approved = false;
  window.on("close", async (event) => {
    if (approved) {
      approved = false;
      return;
    }
    if (closing || !contents.getURL().startsWith(origin + "/")) return;
    event.preventDefault();
    if (saving) return;
    saving = true;
    let timer;
    const saved = await Promise.race([
      contents
        .executeJavaScript("window.openMailFlushDrafts()")
        .catch(() => false),
      new Promise((resolve) => {
        timer = setTimeout(() => resolve(false), 10000);
      }),
    ]);
    clearTimeout(timer);
    if (closing || contents.isDestroyed()) return;
    if (saved === true) {
      saving = false;
      approved = true;
      window.close();
      return;
    }
    if (check) {
      console.error(
        "Window check: draft flush did not confirm the editor write",
      );
      return fail();
    }
    const { response } = await dialog.showMessageBox(window, {
      type: "warning",
      message: "Не все изменения сохранены",
      detail:
        "Вернитесь к черновикам или завершите работу без последних правок.",
      buttons: ["Вернуться", "Выйти без сохранения"],
      defaultId: 0,
      cancelId: 0,
    });
    saving = false;
    if (response === 1 && !contents.isDestroyed()) window.destroy();
  });
  powerMonitor.on("resume", () => {
    if (
      closing ||
      contents.isDestroyed() ||
      !contents.getURL().startsWith(origin + "/")
    )
      return;
    contents
      .executeJavaScript("window.dispatchEvent(new Event('openmail-resume'))")
      .catch(() => {});
  });
  const allowed = (permission, url) =>
    permission === "notifications" && url?.startsWith(origin + "/");
  contents.session.setPermissionRequestHandler(
    (web, permission, callback, details) =>
      callback(web === contents && allowed(permission, details.requestingUrl)),
  );
  contents.session.setPermissionCheckHandler(
    (web, permission, url) =>
      web === contents && allowed(permission, url + "/"),
  );
  contents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://")) shell.openExternal(url);
    return { action: "deny" };
  });
  contents.on("will-navigate", (event, url) => {
    if (!url.startsWith(origin + "/")) event.preventDefault();
  });
  contents.on("will-redirect", (event, url) => {
    if (!url.startsWith(origin + "/")) event.preventDefault();
  });
  window.on("closed", () => stop(0));
  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      {
        label: "OpenMail",
        submenu: [
          {
            label: "Открыть в браузере",
            click: () => shell.openExternal(origin + "/"),
          },
          {
            label: "Выйти",
            accelerator: "Ctrl+Q",
            click: () => window.close(),
          },
        ],
      },
      {
        label: "Правка",
        submenu: [
          { role: "undo", label: "Отменить" },
          { role: "redo", label: "Повторить" },
          { role: "cut", label: "Вырезать" },
          { role: "copy", label: "Копировать" },
          { role: "paste", label: "Вставить" },
          { role: "selectAll", label: "Выбрать всё" },
        ],
      },
      {
        label: "Вид",
        submenu: [
          { role: "zoomIn", label: "Увеличить" },
          { role: "zoomOut", label: "Уменьшить" },
          { role: "resetZoom", label: "Исходный размер" },
          { role: "togglefullscreen", label: "На весь экран" },
        ],
      },
    ]),
  );
  await window.loadFile(path.join(__dirname, "launch.html"));
  window.show();
  if (
    check &&
    !(await contents.executeJavaScript(
      `document.querySelector("#launch img")?.naturalWidth > 0`,
    ))
  )
    throw new Error("Missing launch screen");
}

async function loadMail() {
  const contents = window.webContents;
  const userAgent = contents.getUserAgent() + " OpenMailDesktop/1";
  await window.loadURL(origin + "/", { userAgent });
  if (check) {
    const ok = await contents.executeJavaScript(`(async () => {
      for (let i=0; i<100; i++) {
        if (location.pathname === "/login" && document.querySelector("input[type=password]"))
          return typeof require === "undefined" && typeof process === "undefined"
            && (await fetch("/api/me")).status === 401;
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      return false;
    })()`);
    if (!ok) return fail();
    await contents.executeJavaScript(
      `window.addEventListener("openmail-resume", () => { window.wakeReceived = true }, {once:true})`,
    );
    powerMonitor.emit("resume");
    if (!(await contents.executeJavaScript("window.wakeReceived === true")))
      return fail();
    if (checkPassword) {
      // Use the same-origin renderer request, just like the normal login form.
      if (new URL(contents.getURL()).origin !== origin) return fail();
      const status = await contents.executeJavaScript(`(async () => {
        if (location.origin !== ${JSON.stringify(origin)}) return 0;
        const response = await fetch("/api/auth", {
          method: "POST",
          mode: "same-origin",
          redirect: "error",
          headers: { "Content-Type": "application/json", "X-OpenMail": "1" },
          body: JSON.stringify({
            action: "login",
            email: "fixture@example.org",
            password: ${JSON.stringify(checkPassword)},
          }),
        });
        return response.status;
      })()`);
      if (status < 200 || status >= 300) {
        console.error("Window check: demo login failed", status);
        return fail();
      }
      await window.loadURL(origin + "/app", { userAgent });
      if (new URL(contents.getURL()).origin !== origin) return fail();
    }
    await contents.executeJavaScript(`
      const flush = window.openMailFlushDrafts;
      let dirty = true;
      window.addEventListener("beforeunload", (event) => {
        if (dirty) event.preventDefault();
      });
      window.openMailFlushDrafts = async () => {
        // The real writer must start a POST during flush, not via a later autosave timer.
        let started = false;
        const request = window.fetch;
        window.fetch = (url, options) => {
          if (String(url).startsWith("/api/message/") && options?.method === "POST"
              && JSON.parse(options.body).draft === "Проверка выхода Electron") started = true;
          return request.call(window, url, options);
        };
        let pending;
        try {
          pending = flush();
        } finally {
          window.fetch = request;
        }
        dirty = !(await pending) || (${Boolean(checkPassword)} && !started);
        await new Promise(resolve => setTimeout(resolve, 100));
        return !dirty;
      };
      true;
    `);
    if (checkPassword) {
      const edited = await contents.executeJavaScript(`(async () => {
        for (let i = 0; i < 100; i++) {
          const draft = document.querySelector('textarea[aria-label="Черновик"]');
          if (draft?.value === "Проверка восстановления") {
            const setter = Object.getOwnPropertyDescriptor(
              HTMLTextAreaElement.prototype, "value"
            ).set;
            setter.call(draft, "Проверка выхода Electron");
            draft.dispatchEvent(new Event("input", { bubbles: true }));
            return true;
          }
          await new Promise(resolve => setTimeout(resolve, 100));
        }
        return false;
      })()`);
      if (!edited) {
        console.error("Window check: restored draft not found in editor");
        return fail();
      }
    }
    return window.close();
  }
  clearTimeout(timeout);
}

if (!app.requestSingleInstanceLock()) {
  app.exit(1);
} else {
  app.on("second-instance", () => {
    if (window && !closing) {
      window.restore();
      window.show();
      window.focus();
    }
  });
  app.on("before-quit", (event) => {
    event.preventDefault();
    if (window && !window.isDestroyed()) window.close();
    else stop(0);
  });
  app.on("window-all-closed", () => stop(0));
  app
    .whenReady()
    .then(async () => {
      const splash = openWindow();
      const name =
        process.platform === "win32" ? "OpenMailEngine.exe" : "OpenMailEngine";
      engine = spawn(path.join(process.resourcesPath, name), ["--managed"], {
        windowsHide: true,
        stdio: ["pipe", "pipe", "inherit"],
        env: { ...process.env, OPENMAIL_PORT: new URL(origin).port },
      });
      timeout = setTimeout(fail, 60000);
      engine.stdin.on("error", fail);
      engine.once("error", fail);
      engine.once("close", (code) => {
        if (closing) app.exit(code === 0 ? result : 1);
        else {
          engine = null;
          fail();
        }
      });
      readline.createInterface({ input: engine.stdout }).on("line", (line) => {
        if (!closing && line === `OpenMail: ${origin}/ | Ctrl+C to stop`)
          splash
            .then(() => {
              if (!closing) return loadMail();
            })
            .catch(fail);
      });
      await splash;
    })
    .catch(fail);
}
