package dev.cortex.parser

import com.tom_roush.fontbox.FontBoxFont
import com.tom_roush.fontbox.ttf.TTFParser
import com.tom_roush.fontbox.ttf.TrueTypeFont
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.contentstream.operator.Operator
import com.tom_roush.pdfbox.contentstream.operator.DrawObject
import com.tom_roush.pdfbox.cos.COSBase
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.pdfparser.PDFParser
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageTree
import com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException
import com.tom_roush.pdfbox.pdmodel.font.CIDFontMapping
import com.tom_roush.pdfbox.pdmodel.font.FontMapper
import com.tom_roush.pdfbox.pdmodel.font.FontMapping
import com.tom_roush.pdfbox.pdmodel.font.FontMappers
import com.tom_roush.pdfbox.pdmodel.font.PDCIDSystemInfo
import com.tom_roush.pdfbox.pdmodel.font.PDFont
import com.tom_roush.pdfbox.pdmodel.font.PDFontDescriptor
import com.tom_roush.pdfbox.text.PDFTextStripper
import com.tom_roush.pdfbox.util.Matrix
import com.tom_roush.pdfbox.util.Vector
import java.io.FileDescriptor
import java.io.IOException
import java.io.Writer
import kotlin.math.abs

internal class ParseException(val reason: ParseFailure) : Exception(reason.name)

/** Reads the text of a PDF page by page. Runs only in the parser process. */
internal object PdfReader {
    /**
     * @param skip pages that were read before
     * @param progress called after opening and after each step of a page, so that a stuck document can be noticed
     * @param picture reads a page, counted from 0, as a picture. Null if that is not possible
     */
    fun read(
        input: FileDescriptor,
        overflow: FileDescriptor,
        skip: Int,
        progress: () -> Unit,
        picture: (Int) -> String?,
        page: (ParsedPage) -> Unit,
    ) {
        FontMappers.set(OneFont)
        open(input, overflow).use { document ->
            progress()
            val reader = PageReader(document)
            var count = 0
            var chars = 0L
            for (one in document.pages) {
                if (++count > Limits.PAGES) throw ParseException(ParseFailure.TOO_LARGE)
                if (count <= skip) continue
                var parsed = try {
                    reader.read(one)
                } catch (e: IOException) {
                    ParsedPage("", PageState.DAMAGED)
                } catch (e: RuntimeException) { // PdfBox throws these for values it does not expect.
                    ParsedPage("", PageState.DAMAGED)
                } catch (e: StackOverflowError) {
                    ParsedPage("", PageState.DAMAGED)
                }
                if (parsed.state == PageState.SCAN || (parsed.state == PageState.UNREADABLE && reader.hasItsLetters)) {
                    progress()
                    picture(count - 1)?.let { parsed = ParsedPage(it.take(Limits.PAGE_CHARS), PageState.RECOGNIZED) }
                }
                chars += parsed.text.length
                if (chars > Limits.DOCUMENT_CHARS) throw ParseException(ParseFailure.TOO_LARGE)
                page(parsed)
                progress()
            }
            if (count == 0) throw ParseException(ParseFailure.DAMAGED)
        }
    }

    private fun open(input: FileDescriptor, overflow: FileDescriptor): PDDocument {
        val scratch = Overflow(overflow)
        try {
            val parser = PDFParser(Source(input), "", scratch)
            parser.parse()
            return parser.pdDocument
        } catch (e: InvalidPasswordException) {
            throw ParseException(ParseFailure.LOCKED)
        } catch (e: IOException) {
            // Locked with a certificate instead of a password. PdfBox has no own error for that, only this text.
            val certificate = "decryption material" in e.message.orEmpty()
            throw ParseException(if (certificate) ParseFailure.LOCKED else ParseFailure.DAMAGED)
        }
    }
}

/**
 * Text comes in the order in which the file draws it. That keeps columns apart, sorting by position would mix them.
 */
private class PageReader(private val document: PDDocument) : PDFTextStripper() {
    private lateinit var page: PDPage
    private var glyphs = 0
    private var unknownGlyphs = 0
    private var missingGlyphs = 0
    private var pictureArea = 0.0

    /** If the last page can be drawn as it was meant. Without its font, an old Hindi page shows "fgUnh" to everybody. */
    val hasItsLetters get() = missingGlyphs * 10 <= glyphs

    init {
        lineSeparator = "\n"
        paragraphStart = "\n" // Together with the line break before it, a blank line.
        startPage = 0 // This class picks the page itself, so the page counter stays at 0.
        addOperator(object : DrawObject() {
            override fun process(operator: Operator, arguments: List<COSBase>) {
                val name = arguments.firstOrNull() as? COSName
                if (name != null && context.resources?.isImageXObject(name) == true) {
                    val m = context.graphicsState.currentTransformationMatrix
                    pictureArea += abs(m.scaleX.toDouble() * m.scaleY - m.shearX.toDouble() * m.shearY)
                } else {
                    super.process(operator, arguments)
                }
            }
        })
    }

    fun read(page: PDPage): ParsedPage {
        this.page = page
        glyphs = 0
        unknownGlyphs = 0
        missingGlyphs = 0
        pictureArea = 0.0
        val out = LimitedWriter()
        writeText(document, out)
        val text = out.toString()
        val size = page.cropBox
        val mostlyPicture = pictureArea * 2 >= size.width.toDouble() * size.height
        val state = when {
            unknownGlyphs * 2 > glyphs -> PageState.UNREADABLE
            text.count { !it.isWhitespace() } < FEW_CHARS && mostlyPicture -> PageState.SCAN
            text.isBlank() -> PageState.EMPTY
            lacksLetters(text) -> PageState.INCOMPLETE
            else -> PageState.TEXT
        }
        return ParsedPage(if (state.hasText) text else "", state)
    }

    /** U+FFFD means that the file itself does not know the letter. */
    private fun lacksLetters(text: String): Boolean {
        if ('\uFFFD' !in text) return false
        val words = text.split(' ', '\n').filter { it.isNotEmpty() }
        return words.count { '\uFFFD' in it } * 10 > words.size
    }

    override fun processPages(pages: PDPageTree) {
        if (page.hasContents()) processPage(page)
    }

    override fun showGlyph(matrix: Matrix, font: PDFont, code: Int, displacement: Vector) {
        glyphs++
        if (!font.isEmbedded) missingGlyphs++
        if (font.toUnicode(code) == null || OLD_HINDI_FONT.containsMatchIn(font.name.orEmpty())) unknownGlyphs++
        super.showGlyph(matrix, font, code, displacement)
    }

    private companion object {
        /** A scan often still has a page number or a stamp as text. */
        const val FEW_CHARS = 20

        /** These draw Hindi letters, but the file says they are Latin ones: "fgUnh" stands for हिन्दी. */
        val OLD_HINDI_FONT = Regex("kruti|devlys|chanakya|shusha|walkman|dv-?tt|shree-?dev", RegexOption.IGNORE_CASE)
    }
}

private class LimitedWriter : Writer() {
    private val out = StringBuilder()

    override fun write(buffer: CharArray, offset: Int, length: Int) {
        if (out.length + length > Limits.PAGE_CHARS) throw IOException("Too much text on one page")
        out.appendRange(buffer, offset, offset + length)
    }

    override fun flush() = Unit
    override fun close() = Unit
    override fun toString() = out.toString()
}

/**
 * Stands in for all fonts that a PDF names but does not contain. PdfBox would search all fonts of the phone, for each
 * document again, because this process cannot save the result. For reading text only the widths matter.
 */
private object OneFont : FontMapper {
    private val font: TrueTypeFont by lazy {
        val stream = PDFBoxResourceLoader.getStream("com/tom_roush/pdfbox/resources/ttf/LiberationSans-Regular.ttf")
        TTFParser().parse(stream)
    }

    override fun getTrueTypeFont(name: String?, descriptor: PDFontDescriptor?) = FontMapping(font, true)

    override fun getFontBoxFont(name: String?, descriptor: PDFontDescriptor?) = FontMapping<FontBoxFont>(font, true)

    override fun getCIDFont(name: String?, descriptor: PDFontDescriptor?, system: PDCIDSystemInfo?) =
        CIDFontMapping(null, font, true)
}
