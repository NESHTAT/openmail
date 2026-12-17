import SwiftUI

struct Overview: Decodable {
  struct Letter: Decodable, Identifiable {
    let id, sender, subject: String
  }
  let unread, important, waiting, tasks: Int
  let recent: [Letter]
}

struct Panel: View {
  let data: Overview?
  let select: (String) -> Void
  @AppStorage("showSubjects") private var details = false

  func row(_ title: String, _ symbol: String, _ count: Int) -> some View {
    Button {
      select(title)
    } label: {
      HStack {
        Image(systemName: symbol).frame(width: 20)
        Text(title == "Новые" ? "Непрочитанные" : title)
        Spacer()
        Text(String(count)).monospacedDigit().foregroundStyle(.secondary)
      }.padding(.vertical, 4).contentShape(Rectangle())
    }.buttonStyle(.plain)
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 9) {
      HStack {
        Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 28, height: 28)
        Text("OpenMail").font(.headline)
        Spacer()
        Button {
          select("open")
        } label: {
          Image(systemName: "arrow.up.right.square")
        }.help("Открыть OpenMail")
      }
      if let data {
        Divider()
        row("Новые", "envelope", data.unread)
        row("Важные", "star", data.important)
        row("Ждут ответа", "arrowshape.turn.up.left", data.waiting)
        row("Поручения", "checklist", data.tasks)
        Divider()
        Toggle("Показывать последние письма", isOn: $details)
          .toggleStyle(.switch).controlSize(.small)
          .onChange(of: details) { _ in select("refresh") }
        if details {
          ForEach(data.recent) { letter in
            Button {
              select(letter.id)
            } label: {
              VStack(alignment: .leading, spacing: 3) {
                Text(letter.sender).fontWeight(.medium)
                Text(letter.subject).foregroundStyle(.secondary)
              }.lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }.buttonStyle(.plain)
          }
        }
        Divider()
        HStack {
          Button("Написать") { select("compose") }.buttonStyle(.borderedProminent)
          Button("Сегодня") { select("Сегодня") }
          Spacer()
          Button("Пиксель") { select("chat") }
        }
      } else {
        Text("Откройте ящик в OpenMail, чтобы увидеть сводку.").foregroundStyle(.secondary)
        Button("Открыть OpenMail") { select("open") }
      }
      Divider()
      HStack {
        Text("Текущий ящик").foregroundStyle(.secondary)
        Spacer()
        Button("Завершить") { NSApp.terminate(nil) }.buttonStyle(.plain)
      }.font(.caption)
    }.padding(16).frame(width: 330)
  }
}
