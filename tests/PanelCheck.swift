// Compiled only in the isolated macOS UI check, never in the distributed application.
import AppKit
import WebKit

@MainActor
func checkPanel(_ app: OpenMail) async {
  func log(_ text: String) {
    FileHandle.standardError.write(Data(("Panel: " + text + "\n").utf8))
  }
  func run(_ script: String) async throws {
    try await withCheckedThrowingContinuation { (reply: CheckedContinuation<Void, Error>) in
      app.web.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { result in
        switch result {
        case .failure(let error): reply.resume(throwing: error)
        case .success(let value):
          if value as? Bool == true {
            reply.resume()
          } else {
            reply.resume(throwing: CheckError.page("condition"))
          }
        }
      }
    }
  }
  func expectPage(_ test: String) async throws {
    log(test)
    try await run(
      """
      for (let i=0; i<100; i++) {
        if (\(test)) return true;
        await new Promise(resolve=>setTimeout(resolve,100));
      }
      return false;
      """)
  }
  do {
    for _ in 0..<100 {
      if app.web.url != nil && !app.web.isLoading { break }
      try await Task.sleep(for: .milliseconds(50))
    }
    try await run(
      """
      const bird = document.querySelector('#launch img');
      const bounds = bird.getBoundingClientRect();
      return bird.naturalWidth > 0 && Math.abs(bounds.x + bounds.width/2 - innerWidth/2) < 2
        && document.querySelector('.launch-track').offsetWidth > 0;
      """)
    log("Launch screen OK")
    app.start()
    for _ in 0..<300 {
      if app.ready && app.web.url?.path == "/login" { break }
      try await Task.sleep(for: .milliseconds(100))
    }
    guard app.ready, app.web.url?.path == "/login" else { throw CheckError.page("login") }
    log("login")
    try await expectPage(
      "getComputedStyle(document.querySelector('#launch')).visibility === 'hidden'")
    try await run(
      """
      const post=async(path,data)=>{
        const r=await fetch('/api/'+path,{method:'POST',
          headers:{'Content-Type':'application/json','X-OpenMail':'1'},body:JSON.stringify(data)});
        if(!r.ok) throw Error(path);
      };
      await post('auth',{action:'register',email:'panel@example.org',password:crypto.randomUUID()});
      await post('accounts',{demo:true});
      return true;
      """)
    app.web.reload()
    try await Task.sleep(for: .milliseconds(600))
    try await expectPage("window.openMailPanel?.('',true)?.recent.length > 0")
    try await run(
      """
      window.addEventListener('openmail-resume', () => { window.wakeReceived = true }, {once:true});
      return true;
      """)
    NSWorkspace.shared.notificationCenter.post(name: NSWorkspace.didWakeNotification, object: nil)
    try await expectPage("window.wakeReceived === true")
    try await expectPage("window.openMailPanel().recent.length === 0")
    try await run(
      """
      window.dispatchEvent(new KeyboardEvent('keydown', {code:'KeyK',key:'л',metaKey:true}));
      return true;
      """)
    try await expectPage("document.activeElement.matches('dialog.quick[open] input')")
    try await run(
      """
      window.openMailPanel('compose');
      await new Promise(resolve => setTimeout(resolve, 100));
      return !!document.querySelector('dialog.quick[open]') && !document.querySelector('dialog.composer');
      """)
    try await run("document.querySelector('dialog.quick button').click(); return true")
    try await expectPage("!document.querySelector('dialog.quick')")
    app.window.performClose(nil)
    guard !app.window.isVisible && app.engine.isRunning else { throw CheckError.page("background") }
    app.togglePanel()
    for _ in 0..<50 {
      if app.panel.isShown { break }
      try await Task.sleep(for: .milliseconds(100))
    }
    guard app.panel.isShown, app.panel.contentSize.height > 200 else {
      throw CheckError.page("panel")
    }
    let compact = app.panel.contentSize
    for frame in ["rest", "wave", "blink"] {
      guard NSImage(named: "pixel-" + frame) != nil else { throw CheckError.page("sprite") }
    }
    UserDefaults.standard.set(true, forKey: "showSubjects")
    app.refreshPanel()
    for _ in 0..<50 {
      if app.panel.contentSize.height > compact.height + 70 { break }
      try await Task.sleep(for: .milliseconds(100))
    }
    guard let view = app.panel.contentViewController?.view, app.panel.isShown,
      app.panel.contentSize.height > compact.height + 70,
      app.panel.contentSize.width == compact.width
    else { throw CheckError.page("recent mail") }
    if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
      let icon = NSRect(
        x: 16, y: view.isFlipped ? 16 : view.bounds.height - 72, width: 56, height: 56)
      var frames = Set<Data>()
      for _ in 0..<18 {
        guard let bitmap = view.bitmapImageRepForCachingDisplay(in: icon) else {
          throw CheckError.page("icon")
        }
        view.cacheDisplay(in: icon, to: bitmap)
        if let png = bitmap.representation(using: .png, properties: [:]) { frames.insert(png) }
        try await Task.sleep(for: .milliseconds(55))
      }
      guard frames.count >= 2 else { throw CheckError.page("static icon") }
      log("Pixel changed pose")
    }
    for (name, appearance) in [("light", NSAppearance.Name.aqua), ("dark", .darkAqua)] {
      view.appearance = NSAppearance(named: appearance)
      try await Task.sleep(for: .milliseconds(250))
      guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
        throw CheckError.page("render")
      }
      view.cacheDisplay(in: view.bounds, to: bitmap)
      if let folder = ProcessInfo.processInfo.environment["OPENMAIL_PANEL_SHOTS"] {
        let target = URL(fileURLWithPath: folder).appendingPathComponent("panel-\(name).png")
        try bitmap.representation(using: .png, properties: [:])?.write(to: target)
      }
    }
    UserDefaults.standard.set(false, forKey: "showSubjects")
    app.select("Сегодня")
    try await expectPage("document.querySelector('.briefing')")
    for _ in 0..<20 {
      if app.panel.contentViewController == nil { break }
      try await Task.sleep(for: .milliseconds(50))
    }
    guard !app.panel.isShown && app.panel.contentViewController == nil else {
      throw CheckError.page("panel cleanup")
    }
    app.select("compose")
    try await expectPage("document.querySelector('dialog.composer[open]')")
    guard app.window.isVisible else { throw CheckError.page("reopen") }
    log("WebKit, demo, private summary, Menu Bar, background, Today and composer OK")
    try await run(
      """
      const editor = document.querySelector('[aria-label="Текст письма"]');
      editor.textContent = 'Проверка выхода';
      editor.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
      """)
    log("Quit immediately after editing")
    NSApp.terminate(nil)
  } catch {
    print("Panel check failed:", error)
    app.control.fileHandleForWriting.closeFile()
    exit(1)
  }
}

enum CheckError: Error { case page(String) }
