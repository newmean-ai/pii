package ai.newmean.pii

import org.junit.Assert.assertTrue
import org.junit.Test

// Doubling tests of the span-edge cleaner (criterion 6 of the span-edge note (issue #5)): n, 2n
// and 4n, each the fastest of five runs; a doubling that costs more than three times as much fails. A span with n unpaired
// brackets before a name that ends in n combining marks, and n spans with a full stop.
class SpanEdgesGrowthTest {
    private fun fastest(f: () -> Unit): Double {
        var best = Double.MAX_VALUE
        repeat(5) {
            val t0 = System.nanoTime()
            f()
            best = minOf(best, (System.nanoTime() - t0) / 1e6)
        }
        return best
    }

    private fun grows(name: String, n: Int, make: (Int) -> () -> Unit) {
        make(n)()
        val t = listOf(n, 2 * n, 4 * n).map { fastest(make(it)) }
        val ratios = listOf(t[1] / t[0], t[2] / t[1])
        val line = "$name: n $n/${2 * n}/${4 * n}, ms ${t.map { "%.2f".format(it) }}, ratios ${ratios.map { "%.2f".format(it) }}"
        println(line)
        for (r in ratios) assertTrue(line, r <= 3)
    }

    @Test
    fun longSpans() = skipTiming().let { grows("long span, unpaired brackets and a long cluster", 20000) { n ->
        val text = "(".repeat(n) + "Alice" + "\u0301".repeat(n)
        val span = PiiSpan(0, text.length, "PERSON", PiiSource.MODEL)
        ({ valueSpans(text, listOf(span)); plainSpans(text, listOf(span)) })
    } }

    @Test
    fun manySpans() = skipTiming().let { grows("many spans with a full stop", 4000) { n ->
        val text = List(n) { "Kim Minsu." }.joinToString(" ")
        val spans = List(n) { PiiSpan(it * 11, it * 11 + 10, "PERSON", PiiSource.MODEL) }
        ({ plainSpans(text, spans) })
    } }
}
