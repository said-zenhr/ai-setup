// Clawd status line, after dev.classmethod.jp/en/articles/love-clawd-claude-code/
// Swift port of statusline.js (Node cost ~6% of a core at 1 Hz). Build:
//   swiftc -O ~/.claude/statusline.swift -o ~/.claude/statusline
// Clawd smokes on a 54s behaviour loop; colour shifts at 70% / 90% context.
// Right side = claude-statusline minimal. Frame = wall-clock second; needs refreshInterval = 1.
import Foundation

let input = FileHandle.standardInput.readDataToEndOfFile()
let j = ((try? JSONSerialization.jsonObject(with: input)) as? [String: Any]) ?? [:]
func obj(_ k: String) -> [String: Any] { j[k] as? [String: Any] ?? [:] }
func num(_ o: [String: Any], _ k: String) -> Double? { (o[k] as? NSNumber)?.doubleValue }
var pct = 0.0
if let left = num(obj("context_window"), "remaining_percentage") { pct = 100 - left }

let t = Int(ProcessInfo.processInfo.environment["CLAWD_T"] ?? "") ?? Int(Date().timeIntervalSince1970) // CLAWD_T: test hook
let s = t % 54 // 0-39 idle acts, 40-41 throw cig, 42-49 dance (alternate loops: floss), 50-53 light a new one

// Open eyes are quadrant gaps; L R U D are dark pupils drawn by face().
let EYES = ["open": "▐▛███▜▌", "shut": "▐>███<▌", "left": "▐L███L▌", "right": "▐R███R▌",
            "up": "▐U███U▌", "happy": "▐^███^▌", "down": "▐D███D▌"]
let BODY = "▜█████▛▘"

var feet = " ▘▘ ▝▝", body = BODY, eyes = EYES["open"]!, bob = ""
var ember = [208, 202, 214][t % 3], dot = "▃"
var hold = true, top = "", ground = ""
var smoke = ["  ~  ", "   ~ ", "   ˜ ", "  ˜  ", "  ⠁  ", " ⠈   "][t % 6], mouth = "", ash = "     "
let W = "\u{1b}[97m", X = "\u{1b}[0m"
func E(_ n: Int) -> String { "\u{1b}[38;5;\(n)m" }
func pad(_ str: String, _ n: Int) -> String { str + String(repeating: " ", count: max(0, n - str.count)) }

if [3, 32, 33].contains(s) { eyes = EYES["shut"]! }                    // blink (double at 32)
else if (10...12).contains(s) { eyes = EYES["left"]! }                 // look around
else if (13...15).contains(s) { eyes = EYES["right"]! }
else if s == 1 || s == 38 { eyes = EYES["right"]! }                    // quick glances
else if s == 2 || s == 37 { eyes = EYES["up"]! }
else if s == 39 { eyes = EYES["left"]! }
if (5...8).contains(s) {                                               // yawn
  body = s == 5 || s == 8 ? "▜██o██▛▘" : "▜██O██▛▘"
  if s == 6 || s == 7 { eyes = EYES["shut"]! }
}
if (24...31).contains(s) { bob = s % 2 == 1 ? " " : "" }               // sway
if (16...18).contains(s) { eyes = EYES["shut"]!; ember = 196; smoke = "     " } // drag
if (19...23).contains(s) {                                             // exhale rings rising
  smoke = ["  o  ", "  O  ", " ○ ◯ ", "◯  ˚ ", " ˚   "][s - 19]
  mouth = s == 19 ? "°" : ""
}
if (34...36).contains(s) {                                             // flick ash
  if s == 34 { dot = "▁" }                                             // ember tip drops off
  ash = ["·    ", ".    ", "_    "][s - 34]
}
if (40...41).contains(s) {                                             // throw the cig
  hold = false; eyes = EYES["happy"]!; smoke = ""
  if s == 40 { body = "▜█████▛▝"; top = "   \(W)╱\(E(208))•\(X)" }
  else { ground = "    \(W)▁\(E(208))•\(X)" }
}
if (42...49).contains(s) {                                             // dance
  let k = s - 42
  hold = false
  let lit = k < 4
  if t / 54 % 2 == 1 {                                                 // every other loop: floss
    let f = k % 4                                                      // arms left, centre, right, centre; hips opposite
    eyes = " " + EYES["happy"]!
    body = ["▄▟█████▌ ", " ▟█████▙ ", " ▐█████▙▄", " ▟█████▙ "][f]
    feet = ["   ▘▘ ▝▝", "  ▘▘ ▝▝", " ▘▘ ▝▝", "  ▘▘ ▝▝"][f]
    ground = "    \(W)▁\(E(lit ? 208 : 240))\(lit ? "•" : "·")\(X)"      // cig stays put on the floor
  } else {
    bob = ["", " ", "  ", " "][k % 4]
    body = k % 2 == 1 ? "▟█████▛▘" : "▜█████▙▖"                        // one arm up, other down
    feet = k % 2 == 1 ? " ▌▌ ▝▝" : " ▘▘ ▐▐"                            // one pair stretches, legs stay attached
    eyes = EYES["happy"]!
    ground = String(repeating: " ", count: 4 - [0, 1, 2, 1][k % 4]) + "\(W)▁\(E(lit ? 208 : 240))\(lit ? "•" : "·")\(X)"
  }
  smoke = [" ♪   ", "  ♫  ", " ♪ ♫ ", "♫  ♪ "][k % 4]
}
if s >= 50 {                                                           // new cig: unlit, flame, drag, lit
  ember = [255, 226, 196, 208][s - 50]
  if s == 51 { eyes = EYES["down"]!; smoke = "" }
  if s == 52 { eyes = EYES["shut"]!; smoke = "  o  " }
}
if pct >= 90 && s % 2 == 1 && s < 40 { eyes = EYES["shut"]! }          // exhausted

let (r, g, b) = pct >= 90 ? (198, 74, 58) : pct >= 70 ? (214, 142, 61) : (218, 119, 88)
let FG = "\u{1b}[38;2;\(r);\(g);\(b)m"
func c(_ str: String) -> String { FG + str + X }
// Dark glyphs on a body-coloured background (eyes, yawn mouth); M = tan cig filter with no body bg.
let DARK: [Character: String] = ["L": "▖", "R": "▗", "U": "▀", "D": "▄"]
func face(_ str: String) -> String {
  var out = FG
  for ch in str {
    if ch == "M" { out += "\u{1b}[38;5;180m▃" + FG }
    else if "><oOLRUD^".contains(ch) { out += "\u{1b}[48;2;\(r);\(g);\(b)m\u{1b}[38;5;236m\(DARK[ch] ?? String(ch))\u{1b}[49m" + FG }
    else { out.append(ch) }
  }
  return out + X
}
func grey(_ str: String) -> String { "\u{1b}[90m\(str)\(X)" }

if hold && body == BODY { body = "▜█████▌M" }  // cig in the mouth: filter just outside the body edge

var lines = [
  bob + face(pad(eyes, 8)) + (top.isEmpty ? grey(smoke) : top),
  bob + face(body) + (hold ? "\(W)▃▃\(E(ember))\(dot)\(X)" : "   ") + grey(pad(mouth, 2)),
  bob + c(pad(feet, 8)) + (ground.isEmpty ? grey(ash) : ground),
]

// Right side: same output as claude-statusline `minimal` preset, done in-process (it shelled out to git every second).
let ESC = "\u{1b}["
func paint(_ str: String, _ code: String) -> String { "\(ESC)\(code)m\(str)\(ESC)0m" }
var parts: [String] = []

let cwd = (j["cwd"] as? String) ?? ""
if !cwd.isEmpty {                                                      // directory: ~ for home, last 3 segments full
  let home = NSHomeDirectory()
  var dir = cwd == home ? "~" : cwd.hasPrefix(home + "/") ? "~" + cwd.dropFirst(home.count) : cwd
  let prefix = dir.hasPrefix("~/") ? "~/" : dir.hasPrefix("/") ? "/" : dir == "~" ? "~" : ""
  var segs = String(dir.dropFirst(prefix.count)).split(separator: "/", omittingEmptySubsequences: false).map(String.init)
  if !(segs.count == 1 && segs[0].isEmpty) && segs.count > 3 {
    for i in 0..<(segs.count - 3) where !segs[i].isEmpty { segs[i] = String(segs[i].first!) }
    dir = prefix + segs.joined(separator: "/")
  }
  parts.append(paint(dir, "34"))

  var d = URL(fileURLWithPath: cwd)                                    // git branch: read HEAD, no git process
  while true {
    let dotgit = d.appendingPathComponent(".git")
    var gitdir: URL?
    var isDir: ObjCBool = false
    if FileManager.default.fileExists(atPath: dotgit.path, isDirectory: &isDir) {
      if isDir.boolValue { gitdir = dotgit }
      else if let txt = try? String(contentsOf: dotgit, encoding: .utf8), txt.hasPrefix("gitdir: ") {
        let p = txt.dropFirst(8).trimmingCharacters(in: .whitespacesAndNewlines)
        gitdir = p.hasPrefix("/") ? URL(fileURLWithPath: p) : d.appendingPathComponent(p)
      }
    }
    if let g = gitdir, let head = try? String(contentsOf: g.appendingPathComponent("HEAD"), encoding: .utf8) {
      let h = head.trimmingCharacters(in: .whitespacesAndNewlines)
      parts.append(paint(h.hasPrefix("ref: refs/heads/") ? String(h.dropFirst(16)) : "HEAD", "36"))
      break
    }
    if d.path == "/" { break }
    d = d.deletingLastPathComponent()
  }
}

let model = obj("model")                                               // model: name (1m, effort)
let display = (model["display_name"] as? String) ?? "", mid = (model["id"] as? String) ?? ""
if !display.isEmpty || !mid.isEmpty {
  var name = display, window = ""
  do {
    let re = try! NSRegularExpression(pattern: #"^(.*?)\s*\((\d+(?:\.\d+)?)\s*([mMkK])\s+context\)\s*$"#)
    if let r = re.firstMatch(in: display, range: NSRange(display.startIndex..., in: display)) {
      let ns = display as NSString
      name = ns.substring(with: r.range(at: 1))
      window = ns.substring(with: r.range(at: 2)) + ns.substring(with: r.range(at: 3)).lowercased()
    }
  }
  if name.isEmpty {
    let re = try! NSRegularExpression(pattern: #"^claude-(opus|sonnet|haiku)-(\d+)-(\d+)(?:-\d+)?$"#)
    if let r = re.firstMatch(in: mid, range: NSRange(mid.startIndex..., in: mid)) {
      let ns = mid as NSString, fam = ns.substring(with: r.range(at: 1))
      name = fam.prefix(1).uppercased() + fam.dropFirst() + " " + ns.substring(with: r.range(at: 2)) + "." + ns.substring(with: r.range(at: 3))
    } else { name = mid }
  }
  let details = [window, (obj("effort")["level"] as? String) ?? ""].filter { !$0.isEmpty }.joined(separator: ", ")
  parts.append(paint(details.isEmpty ? name : "\(name) (\(details))", "1"))
}

let cost = num(obj("cost"), "total_cost_usd") ?? 0                     // cost: green, >1 yellow, >5 red
parts.append(paint(String(format: "$%.2f", cost), cost > 5 ? "31" : cost > 1 ? "33" : "32"))
let used = num(obj("context_window"), "used_percentage") ?? 0          // context used: green, >50 yellow, >90 red
parts.append(paint(String(format: "%.0f%%", used), used > 90 ? "31" : used > 50 ? "33" : "32"))

lines[1] += " " + parts.joined(separator: "  ")
print(lines.joined(separator: "\n"))
