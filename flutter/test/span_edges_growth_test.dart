// Doubling tests of the span-edge cleaner (criterion 6 of the span-edge note (issue #5)): n, 2n
// and 4n, each the fastest of five runs; a doubling that costs more than three times as much fails. A span with n unpaired
// brackets before a name that ends in n combining marks (the plain cleaner and what the vault learns), and n spans with a
// full stop.
import 'package:newmean_pii/newmean_pii.dart';
import 'package:newmean_pii/src/vault.dart' show plainSpans;
import 'package:test/test.dart';

import 'growth.dart';

double _fastest(void Function() f) {
  var best = double.infinity;
  for (var i = 0; i < 5; i++) {
    final w = Stopwatch()..start();
    f();
    best = best < w.elapsedMicroseconds / 1000 ? best : w.elapsedMicroseconds / 1000;
  }
  return best;
}

void _grows(String name, int n, void Function() Function(int) make) {
  make(n)();
  final t = [n, 2 * n, 4 * n].map((k) => _fastest(make(k))).toList();
  final ratios = [t[1] / t[0], t[2] / t[1]];
  final line = '$name: n $n/${2 * n}/${4 * n}, ms $t, ratios $ratios';
  print(line);
  for (final r in ratios) {
    expect(r, lessThanOrEqualTo(3), reason: line);
  }
}

void main() {
  test('long spans', () {
    if (skipTiming()) return;
    _grows('long span, unpaired brackets and a long cluster', 20000, (n) {
      final text = '${'(' * n}Alice${'\u0301' * n}';
      final span = PiiSpan(0, text.length, 'PERSON', 'model');
      return () {
        plainSpans(text, [span]);
        applyVaultRedaction(text, [span], PiiVault());
      };
    });
  });

  test('many spans', () {
    if (skipTiming()) return;
    _grows('many spans with a full stop', 4000, (n) {
      final text = List.filled(n, 'Kim Minsu.').join(' ');
      final spans = [for (var i = 0; i < n; i++) PiiSpan(i * 11, i * 11 + 10, 'PERSON', 'model')];
      return () => plainSpans(text, spans);
    });
  });
}
