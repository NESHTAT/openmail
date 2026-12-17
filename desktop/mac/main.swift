import AppKit

let app = NSApplication.shared
let delegate = OpenMail()
app.setActivationPolicy(.regular)
app.delegate = delegate
#if TEST_PANEL
  Task { await checkPanel(delegate) }
#endif
app.run()
