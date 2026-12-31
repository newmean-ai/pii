// Issue #5, span edges (the span-edge note): the shared fixed-span cases of criterion 2
// (python/tests/span_edge_cases.json), run at the span-helper level, and the plain paths' cleaning of the expected
// outputs of the note.
import Foundation
@testable import NewmeanPII
import XCTest

final class SpanEdgesTests: XCTestCase {
  /// The UTF-16 offset of each scalar index of `t`.
  private func units(_ t: String) -> [Int] {
    var u = [0]
    for s in t.unicodeScalars { u.append(u.last! + UTF16.width(s)) }
    return u
  }

  func testSharedCases() throws {
    let url = Fixtures.root.appendingPathComponent("python/tests/span_edge_cases.json")
    guard FileManager.default.fileExists(atPath: url.path) else { throw XCTSkip("no \(url.path)") }
    let cases = (try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any])["cases"] as! [[String: Any]]
    XCTAssertEqual(cases.count, 14000)
    var bad: [String] = []
    for c in cases {
      let text = c["text"] as! String
      let u = units(text)
      let (start, end) = (c["start"] as! Int, c["end"] as! Int)
      let span = PIISpan(in: text, utf16Range: u[start]..<u[end], label: PIILabel(rawValue: c["label"] as! String)!,
                         source: PIISource(rawValue: c["source"] as! String)!)
      for (mode, plain) in [("vault", false), ("plain", true)] {
        let got = valueSpans(text, [span], plain: plain)
        let g: [Int]? = got.first.map { [$0.scalarRange.lowerBound, $0.scalarRange.upperBound] }
        let want = c[mode] as? [Int]
        if g != want { bad.append("\(c["id"]!) \(mode): \(String(describing: g)) want \(String(describing: want))") }
        if let s = got.first, String(text[s.range]) != String(text.unicodeScalars.dropFirst(s.scalarRange.lowerBound).prefix(s.scalarRange.count)) {
          bad.append("\(c["id"]!) \(mode): ranges disagree")
        }
      }
    }
    XCTAssertEqual(Array(bad.prefix(10)), [])
  }

  func testExpectedOutputs() {
    // split grapheme: plain masks the name, the accent stays with its "!"
    let text = "!\u{301}Alice"
    let span = PIISpan(in: text, utf16Range: 0..<text.utf16.count, label: .person)
    XCTAssertEqual(PIIRedactor.applyRedaction(to: text, spans: plainSpans(text, [span]), mode: .tag), "!\u{301}[PERSON]")
    let v = PIIVault()
    XCTAssertEqual(PIIRedactor.applyRedaction(to: text, spans: [span], vault: v), "!\u{301}[PERSON_1]")
    XCTAssertEqual(v.entries.map(\.value), ["Alice"])
    // CRLF
    let crlf = "Kim\r\nLee"
    let s2 = PIISpan(in: crlf, utf16Range: 0..<5, label: .person)
    XCTAssertEqual(PIIRedactor.applyRedaction(to: crlf, spans: plainSpans(crlf, [s2]), mode: .tag), "[PERSON]\r\nLee")
    // x2: a SECRET as marked
    let pw = "pw: \" hunter2 \""
    let s3 = PIISpan(in: pw, utf16Range: 5..<14, label: .secret)
    XCTAssertEqual(PIIRedactor.applyRedaction(to: pw, spans: plainSpans(pw, [s3]), mode: .tag), "pw: \"[SECRET]\"")
  }

  /// Criterion 1 with a real model (nano): `redact`, `redactTable` and a `.custom` replacement mask, return and pass the
  /// cleaned spans.
  func testEntryPointsWithAModel() async throws {
    let dir = try Fixtures.requireModel("nano", "q4")
    let r = try await PIIRedactor(size: .nano, variant: .q4, modelDirectory: dir)
    for text in [
      "He lives at 12 Main St.",
      "The claim (CLM-IND-98271) was filed.",
      "Born on 1990-01-02.",
      "Kim's car. Kim\u{2019}s car.",
      "Call Maria Lopez at 010-1234-5678.",
      "Email kim@example.com, please.",
      "My password is hunter2!",
      "I met Al.",
    ] {
      let found = try await r.detect(text)
      let out = try await r.redact(text)
      let want = plainSpans(text, found)
      XCTAssertEqual(out.spans.map(\.utf16Range), want.map(\.utf16Range), text)
      XCTAssertEqual(out.spans.map(\.label), want.map(\.label), text)
      XCTAssertEqual(plainSpans(text, out.spans).map(\.utf16Range), out.spans.map(\.utf16Range), text)
      XCTAssertEqual(out.text, PIIRedactor.applyRedaction(to: text, spans: out.spans, mode: .tag), text)
      // (the replacement gets the cleaned span's text: each span written back between angle brackets)
      let custom = try await r.redact(text, mode: .custom { _, orig in "<\(orig)>" }).text
      var want2 = "", last = text.startIndex
      for s in out.spans { want2 += text[last..<s.range.lowerBound] + "<" + text[s.range] + ">"; last = s.range.upperBound }
      XCTAssertEqual(custom, want2 + text[last...], text)
    }
    let csv = "name,address\nKim Minsu,12 Main St.\nLee Jiwon,3 Oak Ave.\n"
    let t = try await r.redactTable(csv)
    let table = try await r.detectTable(csv)
    XCTAssertEqual(t.spans.map(\.utf16Range), plainSpans(csv, table).map(\.utf16Range))
  }
}
