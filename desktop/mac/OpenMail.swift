import AppKit
import ServiceManagement
import Sparkle
import SwiftUI
import WebKit

@MainActor
final class OpenMail: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate,
  WKUIDelegate, WKDownloadDelegate, NSPopoverDelegate
{
  let engine = Process()
  lazy var updates = SPUStandardUpdaterController(
    startingUpdater: true, updaterDelegate: nil, userDriverDelegate: nil)

  @objc func automaticChecks(_ item: NSMenuItem) {
    let updater = updates.updater
    updater.automaticallyChecksForUpdates.toggle()
    item.state = updater.automaticallyChecksForUpdates ? .on : .off
  }
  let control = Pipe()
  let output = Pipe()
  let panel = NSPopover()
  let status = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
  let window = NSWindow(
    contentRect: NSRect(x: 0, y: 0, width: 1200, height: 790),
    styleMask: [.titled, .closable, .miniaturizable, .resizable],
    backing: .buffered, defer: false)
  let web: WKWebView = {
    let config = WKWebViewConfiguration()
    config.applicationNameForUserAgent = "OpenMailMac/1"
    #if TEST_PANEL
      config.websiteDataStore = .nonPersistent()
    #endif
    return WKWebView(frame: .zero, configuration: config)
  }()
  let address = URL(string: "http://localhost:18082/")!
  var stopping = false
  var checkingDrafts = false
  var ready = false
  var generation = 0

  func applicationDidFinishLaunching(_ notification: Notification) {
    configureMenu()
    NSWorkspace.shared.notificationCenter.addObserver(
      self, selector: #selector(resumed(_:)), name: NSWorkspace.didWakeNotification, object: nil)
    window.title = "OpenMail"
    window.minSize = NSSize(width: 720, height: 500)
    window.isReleasedWhenClosed = false
    window.delegate = self
    window.center()
    window.setFrameAutosaveName("OpenMail")
    window.contentView = web
    web.underPageBackgroundColor = .windowBackgroundColor
    if let url = Bundle.main.url(forResource: "launch", withExtension: "html"),
      let html = try? String(contentsOf: url, encoding: .utf8)
    {
      web.loadHTMLString(html, baseURL: nil)
    }
    web.navigationDelegate = self
    web.uiDelegate = self
    web.configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
    status.button?.image = menuIcon()
    status.button?.toolTip = "OpenMail"
    status.button?.target = self
    status.button?.action = #selector(togglePanel)
    panel.behavior = .transient
    panel.delegate = self
    show()
    #if !TEST_PANEL
      start()
    #endif
  }

  func menuIcon() -> NSImage {
    let icon = NSImage(size: NSSize(width: 18, height: 18), flipped: true) { _ in
      NSColor.black.setFill()
      let rows = [
        "          ####  ", "         ###### ", "         ### ## ",
        "         #######", "        ######  ", "  #### #######  ",
        "  ###########   ", "   ##########   ", "    ########    ",
        "   ########     ", "  ###  # #      ", " ##   ## ##     ",
      ]
      for (y, row) in rows.enumerated() {
        for (x, pixel) in row.enumerated() where pixel == "#" {
          NSRect(x: x + 1, y: y + 3, width: 1, height: 1).fill()
        }
      }
      return true
    }
    icon.isTemplate = true
    return icon
  }

  func configureMenu() {
    let bar = NSMenu()
    let main = NSMenu(title: "OpenMail")
    bar.addItem(withTitle: main.title, action: nil, keyEquivalent: "").submenu = main
    main.addItem(withTitle: "Открыть OpenMail", action: #selector(show), keyEquivalent: "1")
      .target = self
    main.addItem(withTitle: "Открыть в браузере", action: #selector(browser), keyEquivalent: "")
      .target = self
    let launch = main.addItem(
      withTitle: "Открывать при входе", action: #selector(loginItem(_:)), keyEquivalent: "")
    launch.target = self
    launch.state = SMAppService.mainApp.status == .enabled ? .on : .off
    main.addItem(.separator())
    main.addItem(
      withTitle: "Проверить обновления…",
      action: #selector(SPUStandardUpdaterController.checkForUpdates(_:)), keyEquivalent: ""
    ).target = updates
    let checks = main.addItem(
      withTitle: "Проверять обновления автоматически", action: #selector(automaticChecks(_:)),
      keyEquivalent: "")
    checks.target = self
    checks.state = updates.updater.automaticallyChecksForUpdates ? .on : .off
    main.addItem(.separator())
    main.addItem(
      withTitle: "Скрыть OpenMail", action: #selector(NSApp.hide(_:)), keyEquivalent: "h")
    main.addItem(
      withTitle: "Завершить OpenMail", action: #selector(NSApp.terminate(_:)), keyEquivalent: "q")
    let edit = NSMenu(title: "Правка")
    bar.addItem(withTitle: edit.title, action: nil, keyEquivalent: "").submenu = edit
    for (title, action, key) in [
      ("Отменить", "undo:", "z"), ("Повторить", "redo:", "Z"),
      ("Вырезать", "cut:", "x"), ("Копировать", "copy:", "c"),
      ("Вставить", "paste:", "v"), ("Выбрать всё", "selectAll:", "a"),
    ] {
      edit.addItem(withTitle: title, action: Selector(action), keyEquivalent: key)
    }
    let windows = NSMenu(title: "Окно")
    bar.addItem(withTitle: windows.title, action: nil, keyEquivalent: "").submenu = windows
    windows.addItem(
      withTitle: "Свернуть", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
    windows.addItem(
      withTitle: "Закрыть", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
    NSApp.mainMenu = bar
    NSApp.windowsMenu = windows
  }

  func start() {
    engine.executableURL = Bundle.main.bundleURL.appendingPathComponent(
      "Contents/Helpers/OpenMailEngine")
    engine.arguments = ["--managed"]
    var env = ProcessInfo.processInfo.environment
    env["OPENMAIL_PORT"] = "18082"
    engine.environment = env
    engine.standardInput = control
    engine.standardOutput = output
    engine.terminationHandler = { [weak self] _ in
      // AppKit runs a modal loop while waiting for a .terminateLater reply.
      RunLoop.main.perform(inModes: [.common, .modalPanel]) { [weak self] in
        MainActor.assumeIsolated {
          guard let self else { return }
          if self.stopping {
            NSApp.reply(toApplicationShouldTerminate: true)
          } else {
            self.failed()
          }
        }
      }
    }
    do { try engine.run() } catch {
      failed()
      return
    }
    // Never navigate to an existing listener. Wait for our own bound server.
    let pipe = output.fileHandleForReading
    DispatchQueue.global().async {
      var log = Data()
      while true {
        let chunk = pipe.availableData
        if chunk.isEmpty { return }
        log.append(chunk)
        if log.range(of: Data("OpenMail: http://localhost:18082/".utf8)) != nil {
          DispatchQueue.main.async { self.connected() }
          break
        }
        log = log.suffix(256)
      }
      while !pipe.availableData.isEmpty {}
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 60) { [weak self] in
      if let self, !self.ready && !self.stopping { self.failed() }
    }
  }

  func connected() {
    guard engine.isRunning && !stopping else { return }
    ready = true
    web.load(URLRequest(url: address))
  }

  func failed() {
    ready = false
    web.stopLoading()
    panel.close()
    let alert = NSAlert()
    alert.messageText = "Локальный сервер OpenMail недоступен"
    alert.informativeText =
      "Проверьте, не запущена ли другая копия OpenMail и доступен ли каталог данных."
    alert.runModal()
    NSApp.terminate(nil)
  }

  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    if !engine.isRunning { return .terminateNow }
    if checkingDrafts || stopping { return .terminateLater }
    if ready {
      #if !TEST_PANEL
      let alert = NSAlert()
      alert.messageText = "Завершить OpenMail?"
      alert.informativeText =
        "Чтобы оставить синхронизацию в фоне, просто закройте окно."
      alert.addButton(withTitle: "Завершить")
      alert.addButton(withTitle: "Отмена")
      if alert.runModal() != .alertFirstButtonReturn { return .terminateCancel }
      #endif
      checkingDrafts = true
      let timeout = Timer(timeInterval: 10, repeats: false) { [weak self] _ in
        MainActor.assumeIsolated { self?.finishDraftCheck(false) }
      }
      RunLoop.main.add(timeout, forMode: .common)
      web.callAsyncJavaScript(
        "return await window.openMailFlushDrafts()", arguments: [:], in: nil, in: .page
      ) { [weak self] result in
        guard timeout.isValid else { return }
        timeout.invalidate()
        self?.finishDraftCheck((try? result.get()) as? Bool == true)
      }
    } else {
      stopEngine()
    }
    return .terminateLater
  }

  func finishDraftCheck(_ saved: Bool) {
    guard checkingDrafts else { return }
    checkingDrafts = false
    if !saved {
      let alert = NSAlert()
      alert.messageText = "Не все изменения сохранены"
      alert.informativeText = "Вернитесь к черновикам или завершите работу без последних правок."
      alert.addButton(withTitle: "Вернуться")
      alert.addButton(withTitle: "Выйти без сохранения")
      if alert.runModal() != .alertSecondButtonReturn {
        NSApp.reply(toApplicationShouldTerminate: false)
        window.makeKeyAndOrderFront(nil)
        return
      }
    }
    stopEngine()
  }

  func stopEngine() {
    stopping = true
    panel.close()
    web.stopLoading()
    control.fileHandleForWriting.closeFile()
  }

  func windowShouldClose(_ sender: NSWindow) -> Bool {
    sender.orderOut(nil)
    return false
  }

  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool
  {
    show()
    return true
  }

  @objc func show() {
    panel.close()
    NSApp.activate(ignoringOtherApps: true)
    window.deminiaturize(nil)
    window.makeKeyAndOrderFront(nil)
  }

  @objc func browser() {
    if ready { NSWorkspace.shared.open(address) }
  }

  @objc func loginItem(_ sender: NSMenuItem) {
    let service = SMAppService.mainApp
    defer { sender.state = service.status == .enabled ? .on : .off }
    do {
      switch service.status {
      case .enabled: try service.unregister()
      case .requiresApproval: SMAppService.openSystemSettingsLoginItems()
      default:
        try service.register()
        if service.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
      }
    } catch {
      let alert = NSAlert()
      alert.messageText = "Не удалось изменить автозапуск"
      alert.informativeText =
        "Перенесите OpenMail в «Программы» и проверьте объекты входа в настройках macOS."
      alert.runModal()
    }
  }

  @objc func togglePanel() {
    generation += 1
    if panel.isShown {
      panel.close()
      return
    }
    refreshPanel()
  }

  func popoverDidClose(_ notification: Notification) {
    generation += 1
    panel.contentViewController = nil
  }

  func refreshPanel() {
    generation += 1
    let request = generation
    let details = UserDefaults.standard.bool(forKey: "showSubjects")
    web.callAsyncJavaScript(
      "return window.openMailPanel?.('', details) ?? null",
      arguments: ["details": details], in: nil, in: .page
    ) { [weak self] result in
      guard let self, self.generation == request, let button = self.status.button else { return }
      var data: Overview?
      if case .success(let value) = result, JSONSerialization.isValidJSONObject(value),
        let json = try? JSONSerialization.data(withJSONObject: value)
      {
        data = try? JSONDecoder().decode(Overview.self, from: json)
      }
      let controller = NSHostingController(
        rootView: Panel(data: data) { [weak self] action in
          self?.select(action)
        })
      self.panel.contentViewController = controller
      self.panel.contentSize = controller.view.fittingSize
      if !self.panel.isShown {
        self.panel.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
      }
    }
  }

  func select(_ action: String) {
    if action == "refresh" {
      refreshPanel()
      return
    }
    generation += 1
    show()
    if action != "open" {
      web.callAsyncJavaScript(
        "window.openMailPanel?.(action)", arguments: ["action": action],
        in: nil, in: .page, completionHandler: nil)
    }
  }

  @objc func resumed(_ notification: Notification) {
    guard ready, !stopping, let url = web.url, local(url) else { return }
    web.evaluateJavaScript("window.dispatchEvent(new Event('openmail-resume'))", completionHandler: nil)
  }

  func local(_ url: URL) -> Bool {
    url.scheme == address.scheme && url.host == address.host && url.port == address.port
  }

  func webView(
    _ view: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void
  ) {
    guard let url = action.request.url else {
      decisionHandler(.cancel)
      return
    }
    if !ready && url.absoluteString == "about:blank" {
      decisionHandler(.allow)
    } else if action.shouldPerformDownload
      && (local(url) || url.absoluteString.hasPrefix("blob:http://localhost:18082/"))
    {
      decisionHandler(.download)
    } else if local(url) && action.targetFrame?.isMainFrame == true {
      decisionHandler(.allow)
    } else {
      decisionHandler(.cancel)
      if action.navigationType == .linkActivated && url.scheme == "https" {
        NSWorkspace.shared.open(url)
      }
    }
  }

  func webView(
    _ view: WKWebView, decidePolicyFor response: WKNavigationResponse,
    decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void
  ) {
    let disposition = (response.response as? HTTPURLResponse)?.value(
      forHTTPHeaderField: "Content-Disposition")
    decisionHandler(disposition?.lowercased().hasPrefix("attachment") == true ? .download : .allow)
  }

  func webView(
    _ view: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload
  ) {
    download.delegate = self
  }

  func webView(
    _ view: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload
  ) {
    download.delegate = self
  }

  func download(
    _ download: WKDownload, decideDestinationUsing response: URLResponse,
    suggestedFilename: String, completionHandler: @escaping @MainActor (URL?) -> Void
  ) {
    let save = NSSavePanel()
    save.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
    save.beginSheetModal(for: window) { answer in completionHandler(answer == .OK ? save.url : nil)
    }
  }

  func webView(
    _ view: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
    initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor ([URL]?) -> Void
  ) {
    let picker = NSOpenPanel()
    picker.allowsMultipleSelection = parameters.allowsMultipleSelection
    picker.beginSheetModal(for: window) { answer in
      completionHandler(answer == .OK ? picker.urls : nil)
    }
  }

  func webView(
    _ view: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
    initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor () -> Void
  ) {
    let alert = NSAlert()
    alert.messageText = message
    alert.runModal()
    completionHandler()
  }

  func webView(
    _ view: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
    initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (Bool) -> Void
  ) {
    let alert = NSAlert()
    alert.messageText = message
    alert.addButton(withTitle: "Продолжить")
    alert.addButton(withTitle: "Отмена")
    completionHandler(alert.runModal() == .alertFirstButtonReturn)
  }

  func webView(
    _ view: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
    defaultText: String?, initiatedByFrame frame: WKFrameInfo,
    completionHandler: @escaping @MainActor (String?) -> Void
  ) {
    let alert = NSAlert()
    alert.messageText = prompt
    let input = NSTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24))
    input.stringValue = defaultText ?? ""
    alert.accessoryView = input
    alert.addButton(withTitle: "Вставить")
    alert.addButton(withTitle: "Отмена")
    alert.window.initialFirstResponder = input
    completionHandler(alert.runModal() == .alertFirstButtonReturn ? input.stringValue : nil)
  }
}
