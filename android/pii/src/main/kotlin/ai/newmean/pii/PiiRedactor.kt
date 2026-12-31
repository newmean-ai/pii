package ai.newmean.pii

import ai.newmean.pii.internal.ModelStore
import ai.newmean.pii.internal.NativeBridge
import ai.newmean.pii.internal.Utf8
import android.content.Context
import java.io.File
import java.io.FileNotFoundException
import java.io.IOException
import java.util.concurrent.locks.ReentrantReadWriteLock
import kotlin.concurrent.read
import kotlin.concurrent.write
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Detects and masks personal information on the device with a newmean-pii-<size> model (the same models, defaults and
 * spans as the npm package @newmean-ai/pii). Thread-safe: any number of threads may call [detect], [redact], [detectTable]
 * and [redactTable] at once. Holds the model in native memory until [close].
 */
public class PiiRedactor private constructor(
    private var handle: Long,
    public val size: PiiSize,
    public val variant: PiiVariant,
    labels: Collection<String>,
    /** Whether the pattern layer ([PiiRegex]) runs next to the model. */
    public val regex: Boolean,
    sensitivity: Double,
    /**
     * false (default): emoji are taken out of the text the model reads, so the model does not read them as PII; spans keep the offsets of the
     * input (an emoji inside a span splits it). true: the model reads the text as given (1.0 behaviour).
     */
    public val keepEmoji: Boolean,
    /**
     * true: a span that starts or ends inside a word is widened to the whole word ("R23", not
     * "[ID_NUMBER]23"). A word is a run of letters, digits and marks joined by apostrophes and hyphens; letters of scripts
     * written without spaces (Chinese, Japanese, Thai, Khmer, ...) never extend a span, and a word ends where Hangul meets
     * digits or Latin letters ("010-1234-5678입니다"); Korean particles after a
     * Hangul span stay ("홍길동님께"). Default true (since 1.3.0); false:
     * spans end where the model ends them (1.2 behaviour).
     */
    public val wholeWords: Boolean,
    /**
     * true: on a text the model reads as at most 8 tokens (a survey answer, a table cell), the model needs stronger evidence
     * to read it as a person's name, so short values such as "경기", "남성" or "네이버" are left alone; a lone name is missed a
     * little more often (large: 98.9% → 96.5% of lone names found). Longer texts are unchanged. Default false.
     */
    public val strictShortNames: Boolean,
    lists: UserLists,
) : AutoCloseable {
    private val lock = ReentrantReadWriteLock()
    private val labelBits = PiiLabels.bits(labels)

    // the core's lists handle (0: none); borrowed by every call under the read lock, freed by close()
    private var listsHandle: Long = lists.handle
    private val listsInfo: PiiListsInfo = lists.info

    /** Model release, not the package version: see [info] (packageVersion). */
    public val version: String = PiiModels.VERSION

    /** Labels to mask. */
    public val labels: Set<String> = PiiLabels.ALL.filterTo(LinkedHashSet()) { it in labels }

    /**
     * Moves the decision threshold without reloading the model: > 0 masks more (fewer misses, more over-masking), < 0
     * masks less. Range about -1..1. Same as the npm option `sensitivity`. NaN or an infinity throws
     * [IllegalArgumentException].
     */
    @Volatile
    public var sensitivity: Double = checkSensitivity(sensitivity)
        set(value) {
            field = checkSensitivity(value)
        }

    /** Spans to mask, sorted and non-overlapping, with UTF-16 indices into [text]. Blocking (CPU); call off the main thread. */
    public fun detect(text: String): List<PiiSpan> = spans(text, null)

    /**
     * Table mode for CSV, TSV, semicolon-separated and markdown pipe tables (the npm package's `detectTable`): the whole
     * text is read at once (cells give each other context), spans are clipped to cell values, and a column of short values
     * that the model reads as names, emails, phone numbers or usernames almost throughout is masked whole (source
     * [PiiSource.TABLE]; placeholders such as "N/A" are skipped). Text that is not a table gives the spans of [detect].
     * Blocking (CPU); call off the main thread.
     */
    @JvmOverloads
    public fun detectTable(text: String, options: TableOptions = TableOptions()): List<PiiSpan> = spans(text, options)

    /**
     * [detectTable] and replace each span as [redact] does. Spans never cross cells, so delimiters, quotes and line breaks
     * are kept and the output stays a valid table.
     */
    @JvmOverloads
    public fun redactTable(
        text: String,
        options: TableOptions = TableOptions(),
        mode: RedactMode = RedactMode.TAG,
        maskChar: String = "*",
    ): PiiRedaction {
        // (rule R1 of the span-edge note: the spans masked, returned and given to replace are without what their edges
        // hold that is not part of the value, as the vault learns them; a SECRET as marked, no timestamp cut)
        val spans = plainSpans(text, detectTable(text, options))
        return PiiRedaction(applyRedaction(text, spans, mode, maskChar, null), spans)
    }

    /**
     * [detectTable] and replace each span with [replace] (span, original text). The output stays a valid table as long as
     * [replace] does not insert the delimiter, a quote or a line break.
     */
    public fun redactTable(
        text: String,
        options: TableOptions,
        replace: (span: PiiSpan, original: String) -> String,
    ): PiiRedaction {
        val spans = plainSpans(text, detectTable(text, options)) // (R1)
        return PiiRedaction(applyRedaction(text, spans, RedactMode.TAG, "*", replace), spans)
    }

    private fun spans(text: String, table: TableOptions?): List<PiiSpan> {
        if (text.isEmpty()) return emptyList()
        val extra = extraOf(if (regex) PiiRegex.spans(text) else emptyList())
        val utf8 = Utf8.encode(text)
        val raw = lock.read {
            check(handle != 0L) { "PiiRedactor is closed" }
            if (table == null) {
                NativeBridge.detect(handle, utf8, sensitivity, labelBits, extra, keepEmoji, wholeWords, strictShortNames, listsHandle)
            } else {
                NativeBridge.detectTable(
                    handle, utf8, sensitivity, labelBits, extra, keepEmoji, wholeWords, strictShortNames, listsHandle, table.delimiter.code,
                    table.header, table.vote, table.context.code,
                )
            }
        }
        return List(raw.size / 4) { i ->
            PiiSpan(raw[4 * i], raw[4 * i + 1], PiiLabels.ALL[raw[4 * i + 2]], sourceOf(raw[4 * i + 3]))
        }
    }

    /** [detect] and replace each span: [RedactMode.TAG] -> "[EMAIL]", [RedactMode.MASK] -> "*****", [RedactMode.BLANK] -> removed. */
    @JvmOverloads
    public fun redact(text: String, mode: RedactMode = RedactMode.TAG, maskChar: String = "*"): PiiRedaction {
        val spans = plainSpans(text, detect(text)) // (R1, as redactTable)
        return PiiRedaction(applyRedaction(text, spans, mode, maskChar, null), spans)
    }

    /**
     * [detect] with numbered placeholders that [vault] can undo ("[PERSON_1]", the same value always the same tag). The
     * vault's known values are also masked where they occur again and the model does not find them (source VAULT);
     * placeholder-like text left unmasked is escaped ("［PERSON_1]"). IllegalStateException if the vault is cleared while
     * the model reads the text (nothing is written). Since 1.7.2.
     */
    public fun redact(text: String, vault: PiiVault): PiiRedaction {
        val started = vault.generation
        return vault.redact(text, detect(text), known = true, generation = started)
    }

    /** [detect] and replace each span with [replace] (span, original text). */
    public fun redact(text: String, replace: (span: PiiSpan, original: String) -> String): PiiRedaction {
        val spans = plainSpans(text, detect(text)) // (R1)
        return PiiRedaction(applyRedaction(text, spans, RedactMode.TAG, "*", replace), spans)
    }

    /**
     * Model shape, package and model versions, the two checked model files and the list counts with the caller's listsId, for
     * diagnostics and audit records.
     */
    public fun info(): PiiModelInfo = lock.read {
        check(handle != 0L) { "PiiRedactor is closed" }
        val i = NativeBridge.modelInfo(handle)
        PiiModelInfo(
            i[0], i[1], i[2], i[3], i[4], i[5], if (i[6] == 2) "int4" else "int8",
            packageVersion = NativeBridge.version(), modelVersion = version, size = size, variant = variant,
            model = PiiModels.modelPin(size, variant), tokenizer = PiiModels.tokenizerPin(size), build = NativeBridge.buildInfo(),
            lists = listsInfo,
        )
    }

    internal fun tokenize(text: String): IntArray = lock.read {
        check(handle != 0L) { "PiiRedactor is closed" }
        NativeBridge.tokenize(handle, Utf8.encode(text))
    }

    /** Frees the model and the lists; waits for running calls. Later calls throw IllegalStateException. */
    override fun close() {
        lock.write {
            if (handle != 0L) {
                NativeBridge.modelFree(handle)
                handle = 0L
            }
            if (listsHandle != 0L) {
                NativeBridge.listsFree(listsHandle)
                listsHandle = 0L
            }
        }
    }

    public companion object {
        /**
         * Loads a model from [source] (default: the app's assets, see [PiiModelSource.Assets]) on [Dispatchers.IO].
         *
         * @param size nano, small, medium (default) or large.
         * @param variant weight file; default q4e for large and medium, q4 for small and nano.
         * @param sensitivity > 0 masks more, < 0 masks less (about -1..1); default 0. Must be finite.
         * @param labels labels to mask; default all ([PiiLabels.ALL]). [PiiLabels.LEVEL1] leaves level 2 visible.
         * @param regex also mask a few patterns (email, URL, card/account, phone, Korean resident number); default false.
         * @param keepEmoji true: the model reads emoji too (1.0 behaviour); default false: emoji are never read or masked.
         * @param wholeWords true: spans are widened to whole words ("R23", not "[ID_NUMBER]23"); default true.
         * @param strictShortNames true: texts of at most 8 tokens need stronger evidence to be read as names ("경기", "남성" are
         *   left alone; a lone name is missed a little more often); default false.
         * @param allow values that are not PII in your data ([PiiAllowEntry]): a span whose whole text is an entry is not masked.
         * @param block values that are PII ([PiiBlockEntry]): every whole-word occurrence is masked, whatever [labels] says.
         * @param listsId your name for the lists (1 to 128 code points), shown in [PiiModelInfo.lists] for audit records.
         * @throws PiiListException for an invalid list entry or listsId, before any model file is read.
         */
        public suspend fun create(
            context: Context,
            size: PiiSize = PiiModels.DEFAULT_SIZE,
            variant: PiiVariant = size.defaultVariant,
            sensitivity: Double = 0.0,
            labels: Collection<String> = PiiLabels.ALL,
            regex: Boolean = false,
            source: PiiModelSource = PiiModelSource.Assets(),
            keepEmoji: Boolean = false,
            wholeWords: Boolean = true,
            strictShortNames: Boolean = false,
            allow: List<PiiAllowEntry> = emptyList(),
            block: List<PiiBlockEntry> = emptyList(),
            listsId: String? = null,
        ): PiiRedactor = withContext(Dispatchers.IO) {
            createBlocking(context, size, variant, sensitivity, labels, regex, source, keepEmoji, wholeWords, strictShortNames, allow, block, listsId)
        }

        /** [create] from model files on disk (checked against the pins of [size] and [variant]). */
        public suspend fun create(
            model: File,
            tokenizer: File,
            size: PiiSize = PiiModels.DEFAULT_SIZE,
            variant: PiiVariant = size.defaultVariant,
            sensitivity: Double = 0.0,
            labels: Collection<String> = PiiLabels.ALL,
            regex: Boolean = false,
            keepEmoji: Boolean = false,
            wholeWords: Boolean = true,
            strictShortNames: Boolean = false,
            allow: List<PiiAllowEntry> = emptyList(),
            block: List<PiiBlockEntry> = emptyList(),
            listsId: String? = null,
        ): PiiRedactor = withContext(Dispatchers.IO) {
            createBlocking(model, tokenizer, size, variant, sensitivity, labels, regex, keepEmoji, wholeWords, strictShortNames, allow, block, listsId)
        }

        /** Blocking [create]; call it off the main thread. */
        @JvmStatic
        @JvmOverloads
        @Throws(IOException::class)
        public fun createBlocking(
            context: Context,
            size: PiiSize = PiiModels.DEFAULT_SIZE,
            variant: PiiVariant = size.defaultVariant,
            sensitivity: Double = 0.0,
            labels: Collection<String> = PiiLabels.ALL,
            regex: Boolean = false,
            source: PiiModelSource = PiiModelSource.Assets(),
            keepEmoji: Boolean = false,
            wholeWords: Boolean = true,
            strictShortNames: Boolean = false,
            allow: List<PiiAllowEntry> = emptyList(),
            block: List<PiiBlockEntry> = emptyList(),
            listsId: String? = null,
        ): PiiRedactor = userLists(allow, block, listsId).freeOnError { lists ->
            val modelPin = PiiModels.modelPin(size, variant)
            val tokPin = PiiModels.tokenizerPin(size)
            when (source) {
                is PiiModelSource.Assets -> {
                    val dir = source.folder(size)
                    fun asset(path: String, pin: PiiFilePin): ByteArray = try {
                        context.assets.open(dir + path).use { ModelStore.readVerified(it, pin, "assets/$dir$path") }
                    } catch (e: FileNotFoundException) {
                        throw FileNotFoundException(
                            "assets/$dir$path not found: bundle the model files (see the README) or use PiiModelSource.Download",
                        ).apply { initCause(e) }
                    }
                    load(
                        asset(modelPin.path, modelPin), asset(tokPin.path, tokPin), size, variant, sensitivity, labels, regex, keepEmoji,
                        wholeWords, strictShortNames, lists,
                    )
                }
                is PiiModelSource.Download -> {
                    val root = source.dir ?: File(context.cacheDir, "newmean-pii/${PiiModels.VERSION}")
                    val files = PiiModels.download(
                        File(root, "pii-${size.id}"), size, variant, source.baseUrl ?: PiiModels.baseUrl(size), source.onProgress,
                    )
                    loadFiles(files.model, files.tokenizer, size, variant, sensitivity, labels, regex, keepEmoji, wholeWords, strictShortNames, lists)
                }
            }
        }

        /** Blocking [create] from model files on disk. */
        @JvmStatic
        @JvmOverloads
        @Throws(IOException::class)
        public fun createBlocking(
            model: File,
            tokenizer: File,
            size: PiiSize = PiiModels.DEFAULT_SIZE,
            variant: PiiVariant = size.defaultVariant,
            sensitivity: Double = 0.0,
            labels: Collection<String> = PiiLabels.ALL,
            regex: Boolean = false,
            keepEmoji: Boolean = false,
            wholeWords: Boolean = true,
            strictShortNames: Boolean = false,
            allow: List<PiiAllowEntry> = emptyList(),
            block: List<PiiBlockEntry> = emptyList(),
            listsId: String? = null,
        ): PiiRedactor = userLists(allow, block, listsId).freeOnError { lists ->
            loadFiles(model, tokenizer, size, variant, sensitivity, labels, regex, keepEmoji, wholeWords, strictShortNames, lists)
        }

        /** Blocking [create] from the bytes of the two files (checked against the pins; they may be dropped afterwards). */
        @JvmStatic
        @JvmOverloads
        @Throws(IOException::class)
        public fun fromBytes(
            model: ByteArray,
            tokenizer: ByteArray,
            size: PiiSize = PiiModels.DEFAULT_SIZE,
            variant: PiiVariant = size.defaultVariant,
            sensitivity: Double = 0.0,
            labels: Collection<String> = PiiLabels.ALL,
            regex: Boolean = false,
            keepEmoji: Boolean = false,
            wholeWords: Boolean = true,
            strictShortNames: Boolean = false,
            allow: List<PiiAllowEntry> = emptyList(),
            block: List<PiiBlockEntry> = emptyList(),
            listsId: String? = null,
        ): PiiRedactor = userLists(allow, block, listsId).freeOnError { lists ->
            if (!ModelStore.matches(model, PiiModels.modelPin(size, variant))) throw ModelStore.mismatch("model_${variant.id}.onnx")
            if (!ModelStore.matches(tokenizer, PiiModels.tokenizerPin(size))) throw ModelStore.mismatch(PiiModels.TOKENIZER_PATH)
            load(model, tokenizer, size, variant, sensitivity, labels, regex, keepEmoji, wholeWords, strictShortNames, lists)
        }

        /** [spans] replaced by [vault]'s numbered placeholders, as [redact] with a vault does. Since 1.7.2. */
        @JvmStatic
        public fun applyRedaction(text: String, spans: List<PiiSpan>, vault: PiiVault): String = vault.redact(text, spans, known = false).text

        /** Replaces [spans] in [text] as [redact] does (for spans kept from [detect] or edited by the app). */
        @JvmStatic
        @JvmOverloads
        public fun applyRedaction(
            text: String,
            spans: List<PiiSpan>,
            mode: RedactMode = RedactMode.TAG,
            maskChar: String = "*",
            replace: ((span: PiiSpan, original: String) -> String)? = null,
        ): String = ai.newmean.pii.applyRedaction(text, spans, mode, maskChar, replace)

        /** Matrix kernel the native library runs ("neon+fma" on arm64; on x86_64 "avx2" where the CPU has AVX2, else "sse",
         *  chosen once per process, "avx2+fma" with NEWMEAN_PII_KERNEL=avx2+fma; "scalar" on armeabi-v7a); results are
         *  bit-identical across the kernels without "+fma", and "+fma" (fused multiply-add) differs from them in the last
         *  bits of the logits. */
        @JvmStatic
        public fun buildInfo(): String = NativeBridge.buildInfo()

        /** The lists of the options, validated (here and by the core) before any model file is read. */
        private fun userLists(allow: List<PiiAllowEntry>, block: List<PiiBlockEntry>, listsId: String?): UserLists =
            PreparedLists.of(allow, block, listsId).create()

        /** Frees the lists when [body] fails; on success the redactor it returns owns them. */
        private inline fun UserLists.freeOnError(body: (UserLists) -> PiiRedactor): PiiRedactor = try {
            body(this)
        } catch (t: Throwable) {
            free()
            throw t
        }

        private fun loadFiles(
            model: File,
            tokenizer: File,
            size: PiiSize,
            variant: PiiVariant,
            sensitivity: Double,
            labels: Collection<String>,
            regex: Boolean,
            keepEmoji: Boolean,
            wholeWords: Boolean,
            strictShortNames: Boolean,
            lists: UserLists,
        ): PiiRedactor = load(
            ModelStore.readVerified(model, PiiModels.modelPin(size, variant)),
            ModelStore.readVerified(tokenizer, PiiModels.tokenizerPin(size)),
            size, variant, sensitivity, labels, regex, keepEmoji, wholeWords, strictShortNames, lists,
        )

        private fun load(
            model: ByteArray,
            tokenizer: ByteArray,
            size: PiiSize,
            variant: PiiVariant,
            sensitivity: Double,
            labels: Collection<String>,
            regex: Boolean,
            keepEmoji: Boolean,
            wholeWords: Boolean,
            strictShortNames: Boolean,
            lists: UserLists,
        ): PiiRedactor {
            PiiLabels.bits(labels) // unknown labels fail before the model loads
            checkSensitivity(sensitivity)
            return PiiRedactor(
                NativeBridge.modelLoad(model, tokenizer), size, variant, labels, regex, sensitivity, keepEmoji, wholeWords, strictShortNames,
                lists,
            )
        }

        private fun checkSensitivity(v: Double): Double {
            require(v.isFinite()) { "sensitivity must be a finite number" }
            return v
        }

        // each bit pattern the core emits (PII_SOURCE_*; TABLE and BLOCK alone); anything else is a core this package does not know
        private fun sourceOf(bits: Int): PiiSource = when (bits) {
            1 -> PiiSource.MODEL
            2 -> PiiSource.REGEX
            3 -> PiiSource.MODEL_AND_REGEX
            4 -> PiiSource.TABLE
            8 -> PiiSource.BLOCK
            else -> throw IllegalStateException("unknown span source $bits from the native core")
        }

        private fun extraOf(spans: List<PiiSpan>): IntArray? {
            if (spans.isEmpty()) return null
            val a = IntArray(spans.size * 3)
            spans.forEachIndexed { i, s ->
                a[3 * i] = s.start
                a[3 * i + 1] = s.end
                a[3 * i + 2] = PiiLabels.id(s.label)
            }
            return a
        }
    }
}
