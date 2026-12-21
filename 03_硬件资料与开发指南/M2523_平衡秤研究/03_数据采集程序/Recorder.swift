import CoreBluetooth
import Foundation

setbuf(stdout, nil)
let args = CommandLine.arguments
guard args.count == 4, let parsedTarget = UUID(uuidString: args[1]), let parsedLimit = Double(args[3]),
  parsedLimit > 0
else { exit(2) }
let target = parsedTarget, limit = parsedLimit
let control = args[2]
let epoch = DispatchTime.now().uptimeNanoseconds
func elapsed() -> Double { Double(DispatchTime.now().uptimeNanoseconds - epoch) / 1e9 }
extension Data { var hex: String { map { String(format: "%02X", $0) }.joined() } }
func safe(_ x: Any) -> Any {
  if let b = x as? Data { return b.hex }
  if let a = x as? [Any] { return a.map(safe) }
  if let a = x as? [AnyHashable: Any] {
    return Dictionary(uniqueKeysWithValues: a.map { (String(describing: $0.key), safe($0.value)) })
  }
  if let n = x as? NSNumber { return n }
  return String(describing: x)
}
final class Recorder: NSObject, CBCentralManagerDelegate, CBPeripheralDelegate {
  var central: CBCentralManager!
  var dev: CBPeripheral?
  var tx: CBCharacteristic?
  var n = 0, segment = 0, tick = 0
  var mode = "PRE", state = "idle"
  var last = 0.0, started = 0.0, asked = 0.0
  var hit = false, advert = false
  var intent = ""
  var timeout: Double = 0
  var requestAt = 0.0
  func log(_ event: String, _ a: [String: Any] = [:]) {
    var d = a
    d["t"] = elapsed()
    d["unix"] = Date().timeIntervalSince1970
    d["event"] = event
    d["segment"] = segment
    d["condition"] = mode
    do {
      print(
        String(
          decoding: try JSONSerialization.data(withJSONObject: d, options: [.sortedKeys]),
          as: UTF8.self))
    } catch { fputs("JSON error\n", stderr) }
  }
  func run() {
    log("session", ["target": target.uuidString, "limit": limit])
    central = CBCentralManager(delegate: self, queue: nil)
    Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { _ in self.poll() }
  }
  func poll() {
    tick += 1
    let now = elapsed()
    if let raw = try? String(contentsOfFile: control, encoding: .utf8) {
      let m = raw.trimmingCharacters(in: .whitespacesAndNewlines)
      if m != mode && !m.isEmpty {
        mode = m
        log("label")
        if ["STOP", "CYCLE", "SLEEP"].contains(m) { stop(m) }
        if m == "START" && state == "waiting" { begin() }
      }
    }
    if (started > 0 && now - started >= limit || now > limit + 600) && intent != "STOP" {
      stop("STOP")
    }
    if state == "stopping" && now > timeout { finishStop() }
    if state == "sleep" && now > timeout {
      log("sleepCensored")
      begin()
    }
    if state == "joining" && now - requestAt > 15, let p = dev {
      central.cancelPeripheralConnection(p)
      requestAt = now
    }
    if state == "active" && now - max(last, asked) > 4 && now - asked > 4 {
      log("noFrames")
      begin()
    }
    if let p = dev, p.state == .connected, tick % 4 == 0 { p.readRSSI() }
    if tick % 20 == 0 {
      log("progress", ["n": n, "state": state, "duration": started > 0 ? now - started : 0])
    }
  }
  func stop(_ why: String) {
    intent = why
    guard let p = dev, p.state == .connected, let w = tx, p.canSendWriteWithoutResponse else {
      if why == "STOP" { exit(0) }
      return
    }
    state = "stopping"
    timeout = elapsed() + 2
    log("write", ["hex": "0300", "why": why])
    p.writeValue(Data([3, 0]), for: w, type: .withoutResponse)
  }
  func finishStop() {
    if intent == "SLEEP" {
      state = "sleep"
      timeout = elapsed() + 90
      return
    }
    state = "leaving"
    if let p = dev {
      log("cancel")
      central.cancelPeripheralConnection(p)
    }
    if intent == "STOP" { DispatchQueue.main.asyncAfter(deadline: .now() + 1) { exit(0) } }
  }
  func begin() {
    guard let p = dev, let w = tx, p.canSendWriteWithoutResponse else { return }
    intent = ""
    state = "active"
    asked = elapsed()
    log("write", ["hex": "0200"])
    p.writeValue(Data([2, 0]), for: w, type: .withoutResponse)
  }
  func centralManagerDidUpdateState(_ c: CBCentralManager) {
    log("bluetooth", ["state": c.state.rawValue, "auth": CBManager.authorization.rawValue])
    if c.state == .poweredOn { search(true) }
  }
  func search(_ cached: Bool) {
    guard central.state == .poweredOn, dev == nil else { return }
    state = "scanning"
    advert = false
    log("scan")
    central.scanForPeripherals(
      withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: true])
    if cached, let p = central.retrievePeripherals(withIdentifiers: [target]).first {
      join(p)
    } else {
      DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
        if self.dev == nil, self.state == "scanning",
          let p = self.central.retrievePeripherals(withIdentifiers: [target]).first
        {
          self.join(p)
        }
      }
    }
  }
  func centralManager(
    _ c: CBCentralManager, didDiscover p: CBPeripheral, advertisementData a: [String: Any],
    rssi: NSNumber
  ) {
    guard p.identifier == target else { return }
    if !advert {
      log("advertisement", ["name": p.name ?? "", "ad": safe(a), "rssi": rssi])
      advert = true
    }
    if dev == nil { join(p) }
  }
  func join(_ p: CBPeripheral) {
    segment += 1
    dev = p
    p.delegate = self
    requestAt = elapsed()
    state = "joining"
    log("connect", ["name": p.name ?? "", "preconnected": p.state == .connected])
    central.connect(p)
  }
  func centralManager(_ c: CBCentralManager, didConnect p: CBPeripheral) {
    c.stopScan()
    log(
      "connected",
      [
        "name": p.name ?? "", "maxWrite": p.maximumWriteValueLength(for: .withResponse),
        "maxNoResponse": p.maximumWriteValueLength(for: .withoutResponse),
        "latency": elapsed() - requestAt,
      ])
    p.discoverServices(nil)
    p.readRSSI()
  }
  func lost(_ p: CBPeripheral, _ e: Error?) {
    log("disconnected", ["error": e?.localizedDescription ?? "", "state": state])
    dev = nil
    tx = nil
    hit = false
    state = "idle"
    if intent == "STOP" { exit(0) }
    search(false)
  }
  func centralManager(_ c: CBCentralManager, didDisconnectPeripheral p: CBPeripheral, error: Error?)
  { lost(p, error) }
  func centralManager(_ c: CBCentralManager, didFailToConnect p: CBPeripheral, error: Error?) {
    lost(p, error)
  }
  func peripheral(_ p: CBPeripheral, didReadRSSI rssi: NSNumber, error: Error?) {
    log("rssi", ["value": rssi, "error": error?.localizedDescription ?? ""])
  }
  func peripheral(_ p: CBPeripheral, didDiscoverServices error: Error?) {
    log(
      "services",
      [
        "uuids": p.services?.map { $0.uuid.uuidString } ?? [],
        "error": error?.localizedDescription ?? "",
      ])
    for s in p.services ?? [] {
      p.discoverCharacteristics(nil, for: s)
      p.discoverIncludedServices(nil, for: s)
    }
  }
  func peripheral(_ p: CBPeripheral, didDiscoverIncludedServicesFor s: CBService, error: Error?) {
    log(
      "included",
      [
        "service": s.uuid.uuidString, "uuids": s.includedServices?.map { $0.uuid.uuidString } ?? [],
        "error": error?.localizedDescription ?? "",
      ])
  }
  func key(_ c: CBCharacteristic) -> String {
    (c.service?.uuid.uuidString ?? "?") + "/" + c.uuid.uuidString
  }
  func peripheral(_ p: CBPeripheral, didDiscoverCharacteristicsFor s: CBService, error: Error?) {
    if let e = error {
      log("charError", ["service": s.uuid.uuidString, "error": e.localizedDescription])
    }
    var rx: CBCharacteristic?
    for c in s.characteristics ?? [] {
      log("characteristic", ["key": key(c), "props": c.properties.rawValue])
      p.discoverDescriptors(for: c)
      if c.properties.contains(.read) { p.readValue(for: c) }
      if key(c) == "FFF0/FFF1", c.properties.contains(.notify) { rx = c }
      if key(c) == "FFF0/FFF2", c.properties.contains(.writeWithoutResponse) { tx = c }
    }
    if let r = rx, tx != nil { p.setNotifyValue(true, for: r) }
  }
  func peripheral(_ p: CBPeripheral, didDiscoverDescriptorsFor c: CBCharacteristic, error: Error?) {
    log(
      "descriptors",
      [
        "key": key(c), "uuids": c.descriptors?.map { $0.uuid.uuidString } ?? [],
        "error": error?.localizedDescription ?? "",
      ])
    for d in c.descriptors ?? [] { p.readValue(for: d) }
  }
  func peripheral(_ p: CBPeripheral, didUpdateValueFor d: CBDescriptor, error: Error?) {
    log(
      "descriptor",
      [
        "key": d.characteristic.map(key) ?? "?", "uuid": d.uuid.uuidString,
        "value": d.value.map(safe) ?? "", "error": error?.localizedDescription ?? "",
      ])
  }
  func peripheral(
    _ p: CBPeripheral, didUpdateNotificationStateFor c: CBCharacteristic, error: Error?
  ) {
    log("notify", ["key": key(c), "on": c.isNotifying, "error": error?.localizedDescription ?? ""])
    guard c.isNotifying, error == nil else { return }
    state = "active"
    asked = elapsed()
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) {
      if self.state == "active", !self.hit { self.begin() }
    }
  }
  func peripheral(_ p: CBPeripheral, didUpdateValueFor c: CBCharacteristic, error: Error?) {
    let v = c.value ?? Data()
    if key(c) != "FFF0/FFF1" || error != nil {
      log("read", ["key": key(c), "hex": v.hex, "error": error?.localizedDescription ?? ""])
      return
    }
    if v.count > 0, v.count % 19 == 0, v.prefix(2) == Data([2, 17]) {
      last = elapsed()
      if started == 0 { started = last }
      hit = true
      n += v.count / 19
      log("data", ["n": n, "hex": v.hex])
      return
    }
    log("response", ["hex": v.hex])
    if v == Data([3, 1, 0]), state == "stopping" { finishStop() }
  }
}
let recorder = Recorder()
recorder.run()
RunLoop.main.run()
