// Doubling tests of the span-edge cleaner (criterion 6 of the span-edge note (issue #5)): n, 2n
// and 4n, each the fastest of five runs; a doubling that costs more than three times as much fails. A span with n unpaired
// brackets before a name that ends in n combining marks, and n spans with a full stop.
import Foundation
@testable import NewmeanPII
import XCTest

final class SpanEdgesGrowthTests: XCTestCase {
  private func fastest(_ f: () -> Void) -> Double {
    var best = Double.infinity
    for _ in 0..<5 {
      let t0 = DispatchTime.now().uptimeNanoseconds
      f()
      best = min(best, Double(DispatchTime.now().uptimeNanoseconds - t0) / 1e6)
    }
    return best
  }

  private func grows(_ name: String, _ n: Int, _ make: (Int) -> () -> Void) {
    make(n)()
    let t = [n, 2 * n, 4 * n].map { fastest(make($0)) }
    let ratios = [t[1] / t[0], t[2] / t[1]]
    let line = "\(name): n \(n)/\(2 * n)/\(4 * n), ms \(t.map { String(format: "%.2f", $0) }), ratios \(ratios.map { String(format: "%.2f", $0) })"
    print(line)
    for r in ratios { XCTAssertLessThanOrEqual(r, 3, line) }
  }

  func testLongSpans() throws {
    try skipTiming()
    grows("long span, unpaired brackets and a long cluster", 20000) { n in
      let text = String(repeating: "(", count: n) + "Alice" + String(repeating: "\u{301}", count: n)
      let span = PIISpan(in: text, utf16Range: 0..<text.utf16.count, label: .person)
      return { _ = valueSpans(text, [span]); _ = plainSpans(text, [span]) }
    }
  }

  func testManySpans() throws {
    try skipTiming()
    grows("many spans with a full stop", 4000) { n in
      let text = Array(repeating: "Kim Minsu.", count: n).joined(separator: " ")
      let spans = (0..<n).map { PIISpan(in: text, utf16Range: ($0 * 11)..<($0 * 11 + 10), label: .person) }
      return { _ = plainSpans(text, spans) }
    }
  }
}
