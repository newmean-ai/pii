package ai.newmean.pii

import java.io.File
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test

// Issue #5, span edges (the span-edge note): the shared fixed-span cases of criterion 2
// (python/tests/span_edge_cases.json), run at the span-helper level, and the plain paths' cleaning of the expected outputs
// of the note.
class SpanEdgesTest {
    /** The UTF-16 offset of each code point index of [t]. */
    private fun units(t: String): IntArray {
        val u = ArrayList<Int>()
        u.add(0)
        var i = 0
        while (i < t.length) {
            i += Character.charCount(t.codePointAt(i))
            u.add(i)
        }
        return u.toIntArray()
    }

    @Test
    fun sharedCases() {
        val file = File(System.getProperty("pii.jsModels") ?: "").parentFile?.parentFile?.parentFile?.let { File(it, "python/tests/span_edge_cases.json") }
        assumeTrue("no span_edge_cases.json", file?.isFile == true)
        val cases = JSONObject(file!!.readText()).getJSONArray("cases")
        assertEquals(14000, cases.length())
        val sources = PiiSource.values().associateBy { it.id }
        val bad = ArrayList<String>()
        for (k in 0 until cases.length()) {
            val c = cases.getJSONObject(k)
            val text = c.getString("text")
            val u = units(text)
            val cp = u.withIndex().associate { (i, x) -> x to i }
            val span = PiiSpan(u[c.getInt("start")], u[c.getInt("end")], c.getString("label"), sources.getValue(c.getString("source")))
            for ((mode, plain) in listOf("vault" to false, "plain" to true)) {
                val got = valueSpans(text, listOf(span), plain).firstOrNull()?.let { listOf(cp[it.start], cp[it.end]) }
                val want = c.optJSONArray(mode)?.let { listOf(it.getInt(0), it.getInt(1)) }
                if (got != want) bad.add("${c.getString("id")} $mode: $got want $want")
            }
        }
        assertEquals(emptyList<String>(), bad.take(10))
    }

    @Test
    fun expectedOutputs() {
        val text = "!\u0301Alice"
        val span = PiiSpan(0, text.length, "PERSON", PiiSource.MODEL)
        assertEquals("!\u0301[PERSON]", applyRedaction(text, plainSpans(text, listOf(span)), RedactMode.TAG, "*", null))
        val v = PiiVault()
        assertEquals("!\u0301[PERSON_1]", PiiRedactor.applyRedaction(text, listOf(span), v))
        assertEquals(listOf("Alice"), v.entries.map { it.value })
        val crlf = "Kim\r\nLee"
        assertEquals("[PERSON]\r\nLee", applyRedaction(crlf, plainSpans(crlf, listOf(PiiSpan(0, 5, "PERSON", PiiSource.MODEL))), RedactMode.TAG, "*", null))
        val pw = "pw: \" hunter2 \""
        assertEquals("pw: \"[SECRET]\"", applyRedaction(pw, plainSpans(pw, listOf(PiiSpan(5, 14, "SECRET", PiiSource.MODEL))), RedactMode.TAG, "*", null))
    }

    /** Criterion 1 with a real model (nano): redact, redactTable and the replace lambda mask, return and pass the cleaned
     *  spans. */
    @Test
    fun entryPointsWithAModel() {
        val dir = TestEnv.modelDir(PiiSize.NANO)
        val r = PiiRedactor.createBlocking(File(dir, "onnx/model_q4.onnx"), File(dir, PiiModels.TOKENIZER_PATH), PiiSize.NANO)
        r.use {
            for (text in listOf(
                "He lives at 12 Main St.",
                "The claim (CLM-IND-98271) was filed.",
                "Born on 1990-01-02.",
                "Kim's car. Kim\u2019s car.",
                "Call Maria Lopez at 010-1234-5678.",
                "Email kim@example.com, please.",
                "My password is hunter2!",
                "I met Al.",
            )) {
                val out = r.redact(text)
                assertEquals(text, plainSpans(text, r.detect(text)), out.spans)
                assertEquals(text, out.spans, plainSpans(text, out.spans))
                assertEquals(text, applyRedaction(text, out.spans, RedactMode.TAG, "*", null), out.text)
                val seen = ArrayList<Pair<PiiSpan, String>>()
                r.redact(text) { s, orig -> seen.add(s to orig); "<X>" }
                assertEquals(text, out.spans.map { it to text.substring(it.start, it.end) }, seen)
            }
            val csv = "name,address\nKim Minsu,12 Main St.\nLee Jiwon,3 Oak Ave.\n"
            assertEquals(plainSpans(csv, r.detectTable(csv)), r.redactTable(csv).spans)
        }
    }
}
