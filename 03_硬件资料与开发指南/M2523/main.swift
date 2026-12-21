import AppKit
import CoreBluetooth

setbuf(stdout, nil)
let service = CBUUID(string: "FFF0")
let notify = CBUUID(string: "FFF1")
let write = CBUUID(string: "FFF2")
struct Sample {
  let ms: UInt32
  let adc: [Int]
  let status: UInt8
  init?(_ b: [UInt8]) {
    guard b.count == 19, b[0] == 2, b[1] == 17 else { return nil }
    ms = b[2...5].reduce(UInt32(0)) { ($0 << 8) | UInt32($1) }
    adc = [6, 9, 12, 15].map { i in
      let value = b[i...i + 2].reduce(0) { ($0 << 8) | Int($1) }
      return value >= 0x800000 ? value - 0x1000000 : value
    }
    status = b[18]
  }
}
// Slots A, B, C, D are near-left, far-left, far-right, near-right with the LED near.
struct FootMap: Decodable {
  struct Corner: Decodable {
    let adc_index: Int
    let channel: String
  }
  let corners: [String: Corner]
  let session: String
  static func load() -> (UUID, [Int])? {
    guard let dir = UserDefaults.standard.string(forKey: "layoutRoot") else { return nil }
    let root = URL(fileURLWithPath: dir)
    guard let raw = try? Data(contentsOf: root.appendingPathComponent("01_硬件结构与方位/四角通道映射.json")),
      let map = try? JSONDecoder().decode(FootMap.self, from: raw),
      map.session == "20261220_140834",
      let log = try? FileHandle(
        forReadingFrom: root.appendingPathComponent("04_原始实验数据/20261220_140834/events.jsonl"))
    else { return nil }
    defer { try? log.close() }
    struct Start: Decodable {
      let target: UUID
      let event: String
    }
    guard let header = log.readData(ofLength: 1024).split(separator: 10).first,
      let start = try? JSONDecoder().decode(Start.self, from: Data(header)),
      start.event == "session"
    else { return nil }
    var order: [Int] = []
    for key in ["A", "B", "C", "D"] {
      guard let c = map.corners[key], (0..<4).contains(c.adc_index),
        c.channel == "S" + String(c.adc_index + 1)
      else { return nil }
      order.append(c.adc_index)
    }
    guard order.sorted() == [0, 1, 2, 3] else { return nil }
    return (start.target, order)
  }
}
let footMap = FootMap.load()
if CommandLine.arguments.contains("--test") {
  let example = Sample([2, 17, 0, 0, 3, 232, 255, 252, 0, 0, 8, 0, 0, 12, 0, 0, 16, 0, 0])!
  precondition(
    example.ms == 1000 && example.adc == [-1024, 2048, 3072, 4096] && example.status == 0)
  precondition(Sample([2, 17]) == nil)
  if let (_, order) = footMap {
    precondition(order.map { example.adc[$0] } == [2048, 3072, -1024, 4096])
    print("A B C D", order.map { $0 + 1 })
  }
  print("PASS")
  exit(0)
}

class Scale: NSObject, NSApplicationDelegate, CBCentralManagerDelegate, CBPeripheralDelegate {
  var triedKnown = false
  var otherSeen = Set<UUID>()
  var manager: CBCentralManager!
  var device: CBPeripheral?
  var tx: CBCharacteristic?
  var testing = CommandLine.arguments.contains("--verify")
  let target =
    UserDefaults.standard.string(forKey: "target").flatMap(UUID.init(uuidString:))
    ?? UserDefaults.standard.string(forKey: "verifiedScale").flatMap(UUID.init(uuidString:))
  var samples = 0, bad = 0, first: UInt32 = 0, last: UInt32 = 0
  var latest: Sample?
  var measuring = false, stopping = false, closing = false
  var timer: Timer?
  let window = NSWindow(
    contentRect: NSRect(x: 0, y: 0, width: 500, height: 356),
    styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
  let state = NSTextField(labelWithString: "准备连接")
  let stats = NSTextField(labelWithString: "等待设备")
  let action = NSButton(title: "开始测量", target: nil, action: nil)
  var values = [NSTextField]()
  var cornerLabels = [NSTextField]()
  var displayOrder = [0, 1, 2, 3]
  func bindLayout(_ id: UUID) {
    let known = footMap?.0 == id
    displayOrder = known ? (footMap?.1 ?? [0, 1, 2, 3]) : [0, 1, 2, 3]
    window.title = known ? "M2523  ·  正面朝上，指示灯边靠近你" : "M2523  ·  原始通道，方位未核验"
    for i in 0..<4 {
      let name = known ? ["左近", "左远", "右远", "右近"][i] + "  " : ""
      cornerLabels[i].stringValue = name + "S" + String(displayOrder[i] + 1)
    }
  }
  func applicationDidFinishLaunching(_ notification: Notification) {
    window.title = "M2523  ·  平衡秤"
    window.isReleasedWhenClosed = false
    func label(_ f: NSTextField, _ x: Int, _ y: Int, _ width: Int, _ size: CGFloat) {
      f.frame = NSRect(x: x, y: y, width: width, height: 32)
      f.font = .systemFont(ofSize: size, weight: .medium)
      window.contentView!.addSubview(f)
    }
    label(state, 24, 293, 458, 18)
    for (i, name) in ["S1", "S2", "S3", "S4"].enumerated() {
      let x = i < 2 ? 26 : 268
      let y = (i == 1 || i == 2) ? 206 : 127
      let field = NSTextField(labelWithString: name)
      cornerLabels.append(field)
      label(field, x, y + 28, 196, 14)
      field.textColor = .secondaryLabelColor
      let val = NSTextField(labelWithString: "—")
      label(val, x, y, 196, 25)
      val.font = .monospacedDigitSystemFont(ofSize: 25, weight: .semibold)
      values.append(val)
    }
    label(stats, 24, 75, 464, 13)
    stats.textColor = .secondaryLabelColor
    action.frame = NSRect(x: 20, y: 21, width: 138, height: 38)
    action.target = self
    action.action = #selector(toggle)
    action.isEnabled = false
    window.contentView!.addSubview(action)
    let quit = NSButton(title: "断开并退出", target: self, action: #selector(finish))
    quit.frame = NSRect(x: 342, y: 21, width: 138, height: 38)
    window.contentView!.addSubview(quit)
    window.center()
    window.makeKeyAndOrderFront(nil)
    NSApp.activate(ignoringOtherApps: true)
    Timer.scheduledTimer(withTimeInterval: 0.12, repeats: true) { _ in self.render() }
    manager = CBCentralManager(delegate: self, queue: nil)
  }
  func show(_ text: String) {
    state.stringValue = text
    print(text)
  }
  func render() {
    guard let s = latest else { return }
    for i in 0..<4 { values[i].integerValue = s.adc[displayOrder[i]] }
    let flag = s.status == 0 ? "正常" : s.status == 1 ? "低电压" : "状态 \(s.status)"
    stats.stringValue = "原始 ADC  ·  \(samples) 帧  ·  设备时间 \(s.ms) ms  ·  \(flag)"
  }
  func centralManagerDidUpdateState(_ central: CBCentralManager) {
    switch central.state {
    case .poweredOn: scan()
    case .unauthorized: show("请在系统设置中允许 M2523 使用蓝牙")
    case .poweredOff:
      reset()
      show("请打开 Mac 蓝牙")
    default: show("蓝牙暂不可用")
    }
  }
  func reset() {
    timer?.invalidate()
    device = nil
    tx = nil
    measuring = false
    stopping = false
    action.isEnabled = false
    action.title = "开始测量"
  }
  func scan() {
    latest = nil
    values.forEach { $0.stringValue = "—" }
    stats.stringValue = "请将秤放在附近，断开手机与秤的连接"
    show("正在搜索 WSD-Scale，请唤醒秤…")
    if !triedKnown, let id = target,
      let known = manager.retrievePeripherals(withIdentifiers: [id]).first
    {
      triedKnown = true
      connect(known)
    } else {
      manager.scanForPeripherals(
        withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: true])
    }
  }
  func centralManager(
    _ central: CBCentralManager, didDiscover p: CBPeripheral, advertisementData a: [String: Any],
    rssi: NSNumber
  ) {
    let name = a[CBAdvertisementDataLocalNameKey] as? String ?? p.name
    let services = a[CBAdvertisementDataServiceUUIDsKey] as? [CBUUID] ?? []
    guard device == nil, name == "WSD-Scale", services.contains(service) else { return }
    if let id = target, id != p.identifier {
      if otherSeen.insert(p.identifier).inserted {
        print("other WSD-Scale", p.identifier, rssi)
        show("检测到另一台 WSD-Scale，仍在等待原设备")
      }
      return
    }
    connect(p)
  }
  func connect(_ p: CBPeripheral) {
    manager.stopScan()
    device = p
    bindLayout(p.identifier)
    p.delegate = self
    show("正在连接 WSD-Scale，请保持秤唤醒…")
    manager.connect(p)
    timer = Timer.scheduledTimer(withTimeInterval: 12, repeats: false) { _ in
      self.manager.cancelPeripheralConnection(p)
    }
  }
  func centralManager(_ central: CBCentralManager, didConnect p: CBPeripheral) {
    show("蓝牙已连接，正在核对服务…")
    p.discoverServices([service])
  }
  func centralManager(_ central: CBCentralManager, didFailToConnect p: CBPeripheral, error: Error?)
  { lost(p) }
  func centralManager(
    _ central: CBCentralManager, didDisconnectPeripheral p: CBPeripheral, error: Error?
  ) { lost(p) }
  func lost(_ p: CBPeripheral) {
    guard p == device else { return }
    reset()
    if closing {
      NSApp.terminate(nil)
      return
    }
    show("连接未建立或已断开，正在重试…")
    if manager.state == .poweredOn {
      timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: false) { _ in
        if self.manager.state == .poweredOn && self.device == nil { self.scan() }
      }
    }
  }
  func peripheral(_ p: CBPeripheral, didDiscoverServices error: Error?) {
    guard let s = p.services?.first(where: { $0.uuid == service }) else { return }
    p.discoverCharacteristics([notify, write], for: s)
  }
  func peripheral(_ p: CBPeripheral, didDiscoverCharacteristicsFor s: CBService, error: Error?) {
    guard
      let rx = s.characteristics?.first(where: {
        $0.uuid == notify && $0.properties.contains(.notify)
      }),
      let w = s.characteristics?.first(where: {
        $0.uuid == write && $0.properties.contains(.writeWithoutResponse)
      })
    else {
      show("收发特征不符合协议")
      return
    }
    tx = w
    print("FFF0 FFF1 Notify FFF2 WriteWithoutResponse")
    p.setNotifyValue(true, for: rx)
  }
  func peripheral(
    _ p: CBPeripheral, didUpdateNotificationStateFor c: CBCharacteristic, error: Error?
  ) {
    guard c.isNotifying && error == nil else { return }
    timer?.invalidate()
    stats.stringValue = "四角原始 ADC  ·  等待测量"
    show("WSD-Scale 已连接  ·  就绪")
    action.isEnabled = true
    if testing {
      toggle()
      timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: false) { _ in
        if self.measuring { self.stop() }
      }
    }
  }
  @objc func toggle() {
    if measuring {
      stop()
      return
    }
    guard let p = device, let w = tx, p.canSendWriteWithoutResponse else { return }
    samples = 0
    first = 0
    last = 0
    bad = 0
    latest = nil
    values.forEach { $0.stringValue = "—" }
    stats.stringValue = "等待四角数据…"
    measuring = true
    action.title = "停止测量"
    show("WSD-Scale  ·  等待数据")
    p.writeValue(Data([2, 0]), for: w, type: .withoutResponse)
  }
  func stop() {
    guard !stopping, let p = device, let w = tx else { return }
    timer?.invalidate()
    stopping = true
    action.isEnabled = false
    p.writeValue(Data([3, 0]), for: w, type: .withoutResponse)
    timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: false) { _ in self.stopped(false) }
  }
  func stopped(_ ok: Bool) {
    timer?.invalidate()
    print("frames", samples, "delta_ms", last &- first, "unexpected", bad, "stop_ack", ok)
    stopping = false
    measuring = !ok
    action.title = ok ? "开始测量" : "重试停止"
    action.isEnabled = true
    show(ok ? "WSD-Scale 已连接  ·  测量已停止" : "未确认停止，请重试")
    if closing { NSApp.terminate(nil) }
  }
  func peripheral(_ p: CBPeripheral, didUpdateValueFor c: CBCharacteristic, error: Error?) {
    guard let data = c.value, error == nil, c.uuid == notify else { return }
    let b = [UInt8](data)
    // 实机在首帧前还会发 02 01 xx，协议未定义第三字节的意义。
    if b.count == 3, b[0] == 2, b[1] == 1 { return }
    if b.count == 3, b[0] == 3, b[1] == 1, stopping {
      stopped(b[2] == 0)
      return
    }
    guard measuring else { return }
    guard b.count > 0, b.count % 19 == 0 else {
      if bad < 3 { print("unexpected", b.count, Array(b.prefix(2))) }
      bad += 1
      return
    }
    for offset in stride(from: 0, to: b.count, by: 19) {
      guard let s = Sample(Array(b[offset..<offset + 19])) else {
        bad += 1
        continue
      }
      if samples == 0 {
        testing = false
        UserDefaults.standard.set(p.identifier.uuidString, forKey: "verifiedScale")
        first = s.ms
        show("WSD-Scale 已连接  ·  正在测量")
        print("sensor count", s.adc.count, "status", s.status)
      }
      samples += 1
      last = s.ms
      latest = s
    }
  }
  @objc func finish() {
    closing = true
    if measuring { stop() } else { NSApp.terminate(nil) }
  }
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
  func applicationWillTerminate(_ notification: Notification) {
    manager.stopScan()
    if let p = device {
      if measuring, let w = tx { p.writeValue(Data([3, 0]), for: w, type: .withoutResponse) }
      manager.cancelPeripheralConnection(p)
    }
  }
}
let app = NSApplication.shared
let delegate = Scale()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
