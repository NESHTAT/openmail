import SwiftUI

// Keep using the property wrapper on Command Line Tools without SwiftUIMacros.
private typealias PanelState<Value> = SwiftUI.State<Value>

struct Overview: Decodable {
  struct Letter: Decodable, Identifiable {
    let id, sender, subject: String
  }
  let unread, important, waiting, tasks: Int
  let recent: [Letter]
}

// Three pixel-perfect poses from web/src/courier.tsx, without a video player or a frame timer.
private struct Pixel: View {
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @PanelState private var pose = "rest"
  var body: some View {
    ZStack {
      RoundedRectangle(cornerRadius: 16).fill(Color(red: 0.87, green: 0.92, blue: 1))
      Image(nsImage: NSImage(named: "pixel-\(pose)") ?? NSApp.applicationIconImage).resizable()
        .interpolation(.none).frame(width: 44, height: 44)
        .offset(y: pose == "wave" ? -2 : 0)
    }.frame(width: 56, height: 56)
      .accessibilityHidden(true)
      .task(id: reduceMotion) {
        pose = "rest"
        guard !reduceMotion else { return }
        do {
          while !Task.isCancelled {
            for (frame, duration) in [
              ("rest", 350), ("wave", 180), ("rest", 160), ("wave", 170), ("rest", 2600),
              ("blink", 130), ("rest", 4100), ("blink", 130), ("rest", 3800),
            ] {
              pose = frame
              try await Task.sleep(for: .milliseconds(duration))
            }
          }
        } catch { return }
      }
  }
}

private struct TileStyle: ButtonStyle {
  @Environment(\.accessibilityReduceMotion) private var reduced
  @PanelState private var hovered = false
  func makeBody(configuration: Configuration) -> some View {
    configuration.label
      .background(
        Color.primary.opacity(hovered ? 0.105 : 0.05), in: RoundedRectangle(cornerRadius: 12)
      )
      .scaleEffect(configuration.isPressed && !reduced ? 0.97 : 1)
      .animation(reduced ? nil : .easeOut(duration: 0.14), value: hovered)
      .onHover { hovered = $0 }
  }
}

struct Panel: View {
  let data: Overview?
  let select: (String) -> Void
  @AppStorage("showSubjects") private var details = false

  func tile(_ title: String, _ symbol: String, _ count: Int, _ tint: Color) -> some View {
    Button {
      select(title)
    } label: {
      VStack(alignment: .leading, spacing: 5) {
        HStack {
          Image(systemName: symbol).font(.system(size: 15, weight: .medium)).foregroundStyle(tint)
          Spacer()
          Text(String(count)).font(.system(size: 21, weight: .semibold, design: .rounded))
            .monospacedDigit().lineLimit(1).minimumScaleFactor(0.65)
        }
        Text(title == "Новые" ? "Непрочитанные" : title).font(.system(size: 12, weight: .medium))
      }.padding(.horizontal, 12).padding(.vertical, 10).contentShape(Rectangle())
    }.buttonStyle(TileStyle())
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 13) {
      HStack(spacing: 12) {
        Button {
          select(data == nil ? "open" : "chat")
        } label: {
          Pixel()
        }
        .buttonStyle(.plain).help("Пиксель").accessibilityLabel("Пиксель")
        VStack(alignment: .leading, spacing: 3) {
          Text("OpenMail").font(.system(size: 19, weight: .bold, design: .rounded))
          Text(data == nil ? "Пиксель на связи" : "Сводка текущего ящика").font(.callout)
            .foregroundStyle(.secondary)
        }
        Spacer()
        Button {
          select("open")
        } label: {
          Image(systemName: "arrow.up.right.square")
        }.buttonStyle(.plain).font(.title2).help("Открыть OpenMail").accessibilityLabel(
          "Открыть OpenMail")
      }
      if let data {
        VStack(spacing: 8) {
          HStack(spacing: 8) {
            tile("Новые", "envelope.fill", data.unread, .blue)
            tile("Важные", "star.fill", data.important, .orange)
          }
          HStack(spacing: 8) {
            tile("Ждут ответа", "arrowshape.turn.up.left.fill", data.waiting, .purple)
            tile("Поручения", "checklist", data.tasks, .teal)
          }
        }
        Toggle(isOn: $details) {
          HStack {
            Text("Последние письма")
            Spacer()
          }
        }
        .toggleStyle(.switch).controlSize(.small)
        .font(.headline)
        .help("Показывать отправителей и темы трёх последних входящих")
        .onChange(of: details) { _ in select("refresh") }
        if details {
          if data.recent.isEmpty { Text("Входящих пока нет").foregroundStyle(.secondary) }
          ForEach(data.recent) { letter in
            Button {
              select(letter.id)
            } label: {
              HStack(spacing: 10) {
                Text(String(letter.sender.prefix(1)).uppercased()).font(.headline)
                  .frame(width: 30, height: 30).background(Color.blue.opacity(0.13), in: Circle())
                VStack(alignment: .leading, spacing: 3) {
                  Text(letter.sender).fontWeight(.medium)
                  Text(letter.subject).foregroundStyle(.secondary)
                }.lineLimit(1).truncationMode(.tail).frame(maxWidth: .infinity, alignment: .leading)
              }
              .contentShape(Rectangle())
            }.buttonStyle(.plain)
          }
        }
        HStack(spacing: 8) {
          Button {
            select("compose")
          } label: {
            Label("Написать", systemImage: "square.and.pencil").padding(.vertical, 4)
          }.buttonStyle(.borderedProminent)
          Button("Сегодня") { select("Сегодня") }
          Button("Пиксель") { select("chat") }
        }.controlSize(.large).font(.system(size: 12, weight: .medium))
      } else {
        Text("Откройте ящик в OpenMail, чтобы увидеть сводку.").foregroundStyle(.secondary)
      }
      Divider()
      HStack {
        Button("Открыть OpenMail") { select("open") }.buttonStyle(.plain)
        Spacer()
        Button("Завершить") { NSApp.terminate(nil) }.buttonStyle(.plain)
      }.font(.callout).foregroundStyle(.secondary)
    }.padding(16).frame(width: 360)
  }
}
