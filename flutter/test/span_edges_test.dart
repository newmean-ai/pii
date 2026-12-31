// Issue #5, span edges (the span-edge note): the shared fixed-span cases of criterion 2
// (../python/tests/span_edge_cases.json): the plain cleaner at the span-helper level, the vault cleaner through what the
// vault learns; and the plain paths' cleaning of the expected outputs of the note.
import 'dart:convert';
import 'dart:io';

import 'package:newmean_pii/newmean_pii.dart';
import 'package:newmean_pii/src/vault.dart' show plainSpans;
import 'package:test/test.dart';

import 'paths.dart';

void main() {
  final file = File('../python/tests/span_edge_cases.json');

  test('shared fixed-span cases', () {
    if (!file.existsSync()) {
      markTestSkipped('no ${file.path}');
      return;
    }
    final cases = (jsonDecode(file.readAsStringSync()) as Map<String, dynamic>)['cases'] as List;
    expect(cases.length, 14000);
    final bad = <String>[];
    for (final c in cases.cast<Map<String, dynamic>>()) {
      final text = c['text'] as String;
      final u = codePointToUtf16(text);
      final cp = {for (var i = 0; i < u.length; i++) u[i]: i};
      final span = PiiSpan(u[c['start'] as int], u[c['end'] as int], c['label'] as String, c['source'] as String);
      // plain: the helper
      final got = plainSpans(text, [span]);
      final g = got.isEmpty ? null : [cp[got.first.start], cp[got.first.end]];
      final want = (c['plain'] as List?)?.cast<int>();
      if (jsonEncode(g) != jsonEncode(want)) bad.add('${c['id']} plain: $g want $want');
      // vault: what the vault learns
      // (a block entry never has white space at its edges: a block span of white space only does not occur)
      final blank = text.substring(span.start, span.end).trim().isEmpty;
      if (c['source'] == 'vault' || (c['source'] == 'block' && blank)) continue;
      final v = PiiVault();
      applyVaultRedaction(text, [span], v);
      final learned = [for (final e in v.entries) e.value];
      final marked = text.substring(span.start, span.end);
      final w = (c['vault'] as List?)?.cast<int>();
      final exp = c['source'] == 'block'
          ? (marked.trim().isEmpty ? <String>[] : [marked])
          : (w == null ? <String>[] : [text.substring(u[w[0]], u[w[1]])]);
      if (jsonEncode(learned) != jsonEncode(exp)) bad.add('${c['id']} vault learned $learned want $exp');
    }
    expect(bad.take(10).toList(), isEmpty);
  });

  test('expected outputs of the note', () {
    const text = '!\u0301Alice';
    final span = PiiSpan(0, text.length, 'PERSON', 'model');
    expect(applyRedaction(text, plainSpans(text, [span])), '!\u0301[PERSON]');
    final v = PiiVault();
    expect(applyVaultRedaction(text, [span], v), '!\u0301[PERSON_1]');
    expect([for (final e in v.entries) e.value], ['Alice']);
    const crlf = 'Kim\r\nLee';
    expect(applyRedaction(crlf, plainSpans(crlf, [PiiSpan(0, 5, 'PERSON', 'model')])), '[PERSON]\r\nLee');
    const pw = 'pw: " hunter2 "';
    expect(applyRedaction(pw, plainSpans(pw, [PiiSpan(5, 14, 'SECRET', 'model')])), 'pw: "[SECRET]"');
  });

  // Criterion 1 with a real model (nano): redact, redactTable and replace mask, return and pass the cleaned spans.
  test('the plain entry points with a model', () async {
    if (!hasModel('nano', 'q4')) {
      markTestSkipped('no nano model');
      return;
    }
    final r = await NewmeanPii.create(size: 'nano', modelDir: modelDir('nano'));
    for (final text in [
      "He lives at 12 Main St.",
      "The claim (CLM-IND-98271) was filed.",
      "Born on 1990-01-02.",
      "Kim's car. Kim\u2019s car.",
      "Call Maria Lopez at 010-1234-5678.",
      "Email kim@example.com, please.",
      "My password is hunter2!",
      "I met Al.",
    ]) {
      final out = await r.redact(text);
      final want = plainSpans(text, await r.detect(text));
      expect(
        [for (final s in out.spans) '${s.start}-${s.end}-${s.label}'],
        [for (final s in want) '${s.start}-${s.end}-${s.label}'],
        reason: text,
      );
      expect(out.text, applyRedaction(text, out.spans), reason: text);
      final seen = <String>[];
      await r.redact(
        text,
        replace: (s, orig) {
          seen.add(orig);
          return '<X>';
        },
      );
      expect(seen, [for (final s in out.spans) text.substring(s.start, s.end)], reason: text);
    }
    const csv = 'name,address\nKim Minsu,12 Main St.\nLee Jiwon,3 Oak Ave.\n';
    final t = await r.redactTable(csv);
    expect(
      [for (final s in t.spans) '${s.start}-${s.end}'],
      [for (final s in plainSpans(csv, await r.detectTable(csv))) '${s.start}-${s.end}'],
    );
    await r.dispose();
  });
}
