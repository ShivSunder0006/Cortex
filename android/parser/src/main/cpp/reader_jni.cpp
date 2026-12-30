// The bridge between PictureReader.kt and reader.h. Runs only in the parser process, which reads one file and then ends.
#include <android/bitmap.h>
#include <jni.h>
#include <unistd.h>
#include "reader.h"
static ncnn::Net det;
static Reader readers[2];

extern "C" JNIEXPORT jboolean JNICALL Java_dev_cortex_parser_PictureReader_load(JNIEnv* env, jobject, jintArray descriptors) {
    if (env->GetArrayLength(descriptors) != 8) return false;
    jint d[8]; env->GetIntArrayRegion(descriptors, 0, 8, d);
    FILE* f[8]; for (int i = 0; i < 8; i++) if (!(f[i] = fdopen(d[i], "rb"))) close(d[i]);
    bool ok = load(det, f[0], f[1]) && load(readers[0], f[2], f[3], f[4]) && load(readers[1], f[5], f[6], f[7]);
    for (auto one : f) if (one) fclose(one);
    return ok;
}

// UTF-8, because the strings of JNI use another form for some letters. Null if there was not enough time.
extern "C" JNIEXPORT jbyteArray JNICALL Java_dev_cortex_parser_PictureReader_read(JNIEnv* env, jobject, jobject bitmap, jlong millis, jint turn) {
    stop_at = now() + millis / 1000.; AndroidBitmapInfo info; void* pixels;
    if (AndroidBitmap_getInfo(env, bitmap, &info) || info.format != ANDROID_BITMAP_FORMAT_RGBA_8888 || AndroidBitmap_lockPixels(env, bitmap, &pixels)) return nullptr;
    Picture p; p.w = info.width; p.h = info.height; p.px.resize((size_t)p.w * p.h * 3);
    for (int y = 0; y < p.h; y++) {
        auto from = (const unsigned char*)pixels + (size_t)y * info.stride; auto to = &p.px[(size_t)y * p.w * 3];
        for (int x = 0; x < p.w; x++) copy_n(from + x * 4, 3, to + x * 3);
    }
    AndroidBitmap_unlockPixels(env, bitmap);
    Page page; if (!read_page(det, readers, p, page, turn)) return nullptr;
    string s = layout::text(page.lines, page.order);
    jbyteArray out = env->NewByteArray(s.size()); if (out) env->SetByteArrayRegion(out, 0, s.size(), (const jbyte*)s.data());
    return out;
}
