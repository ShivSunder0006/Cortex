package dev.cortex.parser;

import android.os.ParcelFileDescriptor;

oneway interface IParser {
    /**
     * Reads one document and writes the frames of `Frames.kt` to `output`.
     * @param models for pages that are pictures, or empty
     * @param readFrom pages before this one are not read as pictures
     * @param turns pairs of a page and how it is turned, see `DocumentParser.read`
     */
    void parse(in ParcelFileDescriptor input, String kind, in ParcelFileDescriptor overflow, in ParcelFileDescriptor output, int skip, long pageMillis, in ParcelFileDescriptor[] models, int readFrom, in int[] turns);

    /** Ends the process, also while it is busy. The next document gets a new one. */
    void exit();
}
