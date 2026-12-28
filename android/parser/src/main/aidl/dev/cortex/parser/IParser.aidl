package dev.cortex.parser;

import android.os.ParcelFileDescriptor;

oneway interface IParser {
    /** Reads one document and writes the frames of `Frames.kt` to `output`. */
    void parse(in ParcelFileDescriptor input, String kind, in ParcelFileDescriptor overflow, in ParcelFileDescriptor output, int skip, long pageMillis);

    /** Ends the process, also while it is busy. The next document gets a new one. */
    void exit();
}
