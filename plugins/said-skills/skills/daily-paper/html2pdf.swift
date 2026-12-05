// Save an HTML page as a US Letter PDF with the Mac's own Safari engine (no Chrome needed).
// Each <section class="page"> becomes one sheet (no sections: the whole page is one sheet).
// Every sheet is shrunk to fit, so nothing can spill onto an extra page.
// usage: swift html2pdf.swift page.html page.pdf -> makes the PDF, prints "pages: N"
// swift html2pdf.swift --pages page.pdf -> prints "pages: N"
import AppKit
import PDFKit
import WebKit
let args = CommandLine.arguments
func pages(_ path: String) -> Int { PDFDocument(url: URL(fileURLWithPath: path))?.pageCount ?? 0 }
if args.count == 3 && args[1] == "--pages" { print("pages: \(pages(args[2]))"); exit(0) }
guard args.count == 3 else { print("usage: swift html2pdf.swift page.html page.pdf"); exit(2) }
let input = URL(fileURLWithPath: args[1]), output = URL(fileURLWithPath: args[2])
let app = NSApplication.shared
let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 816, height: 1056)) // 8.5 x 11 in at 96 px per inch
var started = false
let sheetSlices = """
JSON.stringify((() => {
const s = [...document.querySelectorAll('section.page')].map(e => { const r = e.getBoundingClientRect(); return [r.top + scrollY, r.bottom + scrollY]; });
return s.length ? s : [[0, document.documentElement.scrollHeight]];
})())
"""
func writeLetter(_ data: Data, cssHeight: Double, slices: [[Double]]) {
guard let doc = PDFDocument(data: data), let page = doc.page(at: 0) else { print("no page rendered"); exit(1) }
let src = page.bounds(for: .mediaBox)
let pt = src.height / cssHeight // PDF points per CSS pixel
var sheet = CGRect(x: 0, y: 0, width: 612, height: 792)
guard let ctx = CGContext(output as CFURL, mediaBox: &sheet, nil) else { print("cannot write \(output.path)"); exit(1) }
for slice in slices {
let top = slice[0] * pt, height = (slice[1] - slice[0]) * pt
let k = min(sheet.width / src.width, sheet.height / height)
ctx.beginPDFPage(nil)
ctx.saveGState()
ctx.clip(to: CGRect(x: 0, y: sheet.height - height * k, width: sheet.width, height: height * k))
ctx.translateBy(x: (sheet.width - src.width * k) / 2, y: sheet.height - (src.height - top) * k)
ctx.scaleBy(x: k, y: k)
page.draw(with: .mediaBox, to: ctx)
ctx.restoreGState()
ctx.endPDFPage()
}
ctx.closePDF()
_ = doc.pageCount // keep the document alive while its page draws
print("pages: \(pages(output.path))")
exit(0)
}
class Loader: NSObject, WKNavigationDelegate {
func webView(_ w: WKWebView, didFinish navigation: WKNavigation!) {
if started { return }
started = true
DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) { // give the photos time to load
w.evaluateJavaScript("document.documentElement.scrollHeight") { h, _ in
let height = max(1056, (h as? Double) ?? 1056)
w.frame = NSRect(x: 0, y: 0, width: 816, height: height)
w.evaluateJavaScript(sheetSlices) { json, _ in
let slices = (try? JSONSerialization.jsonObject(with: Data(((json as? String) ?? "[]").utf8))) as? [[Double]] ?? []
let cfg = WKPDFConfiguration()
cfg.rect = CGRect(x: 0, y: 0, width: 816, height: height)
w.createPDF(configuration: cfg) { result in
switch result {
case .success(let data): writeLetter(data, cssHeight: height, slices: slices.isEmpty ? [[0, height]] : slices)
case .failure(let e): print("failed: \(e)"); exit(1)
}
}
}
}
}
}
}
let loader = Loader()
web.navigationDelegate = loader
web.loadFileURL(input, allowingReadAccessTo: input.deletingLastPathComponent())
DispatchQueue.main.asyncAfter(deadline: .now() + 40) { print("timed out"); exit(1) } // never hang a 6 AM run
app.run()
