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
    for _ in 0..<300 {
      if app.ready && app.web.url?.path == "/login" { break }
      try await Task.sleep(for: .milliseconds(100))
    }
    guard app.ready, app.web.url?.path == "/login" else { throw CheckError.page("login") }
    log("login")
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
    try await expectPage("window.openMailPanel().recent.length === 0")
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
    app.select("Сегодня")
    try await expectPage("document.querySelector('.briefing')")
    app.select("compose")
    try await expectPage("document.querySelector('dialog.composer[open]')")
    guard app.window.isVisible else { throw CheckError.page("reopen") }
    log("WebKit, demo, private summary, Menu Bar, background, Today and composer OK")
    app.ready = false
    NSApp.terminate(nil)
  } catch {
    print("Panel check failed:", error)
    app.control.fileHandleForWriting.closeFile()
    exit(1)
  }
}

enum CheckError: Error { case page(String) }
