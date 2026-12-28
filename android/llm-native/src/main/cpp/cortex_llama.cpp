// Thin JNI bridge over llama.cpp. It only exposes what Cortex needs and holds no policy:
// prompts, token budgets, threads and unloading are all decided in Kotlin.
//
// Text crosses the boundary as UTF-8 byte arrays. JNI's own string functions use "modified
// UTF-8", which corrupts emoji and other characters outside the basic plane.
//
// A Session is not thread-safe, except for nativeCancel, which may be called from any thread.

#include <jni.h>
#include <android/log.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <string>
#include <vector>

#include "ggml-backend.h"
#include "llama.h"

namespace {

constexpr const char * TAG = "cortex_llama";

struct Session {
    llama_context   * ctx     = nullptr;
    llama_batch_ext * batch   = nullptr;
    llama_sampler   * sampler = nullptr;
    const llama_vocab * vocab = nullptr;
    int  n_batch = 0;
    int  n_past  = 0;
    int  n_embd  = 0;
    bool embedding = false;
    std::atomic<bool> cancel{false};

    ~Session() {
        if (sampler) llama_sampler_free(sampler);
        if (batch)   llama_batch_ext_free(batch);
        if (ctx)     llama_free(ctx);
    }
};

void log_callback(ggml_log_level level, const char * text, void *) {
    // Info and debug output is very chatty during loading, so only problems are kept.
    if (level == GGML_LOG_LEVEL_ERROR) {
        __android_log_write(ANDROID_LOG_ERROR, TAG, text);
    } else if (level == GGML_LOG_LEVEL_WARN) {
        __android_log_write(ANDROID_LOG_WARN, TAG, text);
    }
}

void throw_state(JNIEnv * env, const std::string & message) {
    env->ThrowNew(env->FindClass("java/lang/IllegalStateException"), message.c_str());
}

std::string to_string(JNIEnv * env, jbyteArray bytes) {
    const jsize n = env->GetArrayLength(bytes);
    std::string out(static_cast<size_t>(n), '\0');
    env->GetByteArrayRegion(bytes, 0, n, reinterpret_cast<jbyte *>(&out[0]));
    return out;
}

jbyteArray to_bytes(JNIEnv * env, const char * data, size_t size) {
    jbyteArray out = env->NewByteArray(static_cast<jsize>(size));
    if (out) env->SetByteArrayRegion(out, 0, static_cast<jsize>(size), reinterpret_cast<const jbyte *>(data));
    return out;
}

std::vector<llama_token> to_tokens(JNIEnv * env, jintArray array) {
    std::vector<llama_token> out(static_cast<size_t>(env->GetArrayLength(array)));
    env->GetIntArrayRegion(array, 0, static_cast<jsize>(out.size()), out.data());
    return out;
}

Session     * as_session(jlong handle) { return reinterpret_cast<Session *>(handle); }
llama_model * as_model(jlong handle)   { return reinterpret_cast<llama_model *>(handle); }

// Fills the batch with tokens at consecutive positions. Returns false if a token is rejected.
bool fill_batch(Session * s, const llama_token * tokens, int n, int first_pos, bool all_outputs) {
    llama_batch_ext_clear(s->batch);
    for (int i = 0; i < n; ++i) {
        const int32_t idx = llama_batch_ext_add_token(s->batch, 0, tokens[i]);
        if (idx < 0) return false;
        const llama_pos pos = first_pos + i;
        if (!llama_batch_ext_set_pos(s->batch, idx, &pos)) return false;
        const bool output = all_outputs || i == n - 1;
        const bool ok = s->embedding ? llama_batch_ext_set_output_embd(s->batch, idx, output)
                                     : llama_batch_ext_set_output_logits(s->batch, idx, output);
        if (!ok) return false;
    }
    return true;
}

void normalize(float * v, int n) {
    double sum = 0;
    for (int i = 0; i < n; ++i) sum += static_cast<double>(v[i]) * v[i];
    const float scale = sum > 0 ? static_cast<float>(1.0 / std::sqrt(sum)) : 0.0f;
    for (int i = 0; i < n; ++i) v[i] *= scale;
}

} // namespace

#define JNI_FN(ret, name) extern "C" JNIEXPORT ret JNICALL Java_dev_cortex_llm_LlamaNative_##name

JNI_FN(jint, nativeInit)(JNIEnv * env, jobject, jbyteArray lib_dir) {
    llama_log_set(log_callback, nullptr);
    const std::string path = to_string(env, lib_dir);
    if (path.size() > 3 && path.compare(path.size() - 3, 3, ".so") == 0) {
        ggml_backend_load(path.c_str());  // one chosen CPU library
    } else {
        // Picks the CPU library that best fits this phone's instruction set.
        ggml_backend_load_all_from_path(path.c_str());
    }
    llama_backend_init();
    return static_cast<jint>(ggml_backend_reg_count());
}

JNI_FN(jbyteArray, nativeSystemInfo)(JNIEnv * env, jobject) {
    const std::string info = llama_print_system_info();
    return to_bytes(env, info.data(), info.size());
}

JNI_FN(jlong, nativeLoadModel)(JNIEnv * env, jobject, jbyteArray path, jboolean mmap, jboolean repack,
                               jboolean words_only) {
    llama_model_params params = llama_model_default_params();
    params.load_mode       = mmap ? LLAMA_LOAD_MODE_MMAP : LLAMA_LOAD_MODE_NONE;
    params.use_extra_bufts = repack;
    params.n_gpu_layers    = 0;
    params.vocab_only      = words_only;
    llama_model * model = llama_model_load_from_file(to_string(env, path).c_str(), params);
    if (!model) {
        throw_state(env, "The model file could not be loaded");
        return 0;
    }
    return reinterpret_cast<jlong>(model);
}

JNI_FN(void, nativeFreeModel)(JNIEnv *, jobject, jlong model) { llama_model_free(as_model(model)); }

// [size in bytes, parameters, vocabulary size, embedding size, training context, class outputs]
JNI_FN(jlongArray, nativeModelInfo)(JNIEnv * env, jobject, jlong handle) {
    const llama_model * m = as_model(handle);
    const jlong values[] = {
        static_cast<jlong>(llama_model_size(m)),
        static_cast<jlong>(llama_model_n_params(m)),
        static_cast<jlong>(llama_vocab_n_tokens(llama_model_get_vocab(m))),
        static_cast<jlong>(llama_model_n_embd(m)),
        static_cast<jlong>(llama_model_n_ctx_train(m)),
        static_cast<jlong>(llama_model_n_cls_out(m)),
    };
    jlongArray out = env->NewLongArray(6);
    if (out) env->SetLongArrayRegion(out, 0, 6, values);
    return out;
}

JNI_FN(jbyteArray, nativeModelDescription)(JNIEnv * env, jobject, jlong handle) {
    char buf[256] = {0};
    llama_model_desc(as_model(handle), buf, sizeof(buf));
    return to_bytes(env, buf, strnlen(buf, sizeof(buf)));
}

// pooling: -2 means text generation. Any other value is a llama_pooling_type.
JNI_FN(jlong, nativeNewSession)(JNIEnv * env, jobject, jlong handle, jint n_ctx, jint n_batch,
                                jint n_threads, jint pooling, jboolean quantized_cache) {
    llama_model * model = as_model(handle);
    auto * s = new Session();
    s->embedding = pooling != -2;

    llama_context_params params = llama_context_default_params();
    params.n_ctx           = static_cast<uint32_t>(n_ctx);
    // An encoder attends to the whole text at once, so it has to fit in one physical batch.
    params.n_batch         = static_cast<uint32_t>(s->embedding ? n_ctx : std::min(n_batch, n_ctx));
    params.n_ubatch        = params.n_batch;
    params.n_threads       = n_threads;
    params.n_threads_batch = n_threads;
    params.embeddings      = s->embedding;
    if (s->embedding) {
        params.pooling_type = static_cast<enum llama_pooling_type>(pooling);
    } else {
        // Lets a cancelled request stop in the middle of a long prompt, not only between tokens.
        params.abort_callback      = [](void * data) { return static_cast<Session *>(data)->cancel.load(); };
        params.abort_callback_data = s;
        if (quantized_cache) {
            params.type_k = GGML_TYPE_Q8_0;
            params.type_v = GGML_TYPE_Q8_0;
            params.flash_attn_type = LLAMA_FLASH_ATTN_TYPE_ENABLED;
        }
    }

    s->ctx = llama_init_from_model(model, params);
    if (!s->ctx) {
        delete s;
        throw_state(env, "The model context could not be created");
        return 0;
    }
    s->batch   = llama_batch_ext_init(s->ctx);
    s->vocab   = llama_model_get_vocab(model);
    s->n_batch = static_cast<int>(llama_n_batch(s->ctx));
    s->n_embd  = llama_model_n_embd_out(model);
    if (!s->embedding) {
        s->sampler = llama_sampler_chain_init(llama_sampler_chain_default_params());
        llama_sampler_chain_add(s->sampler, llama_sampler_init_greedy());
    }
    return reinterpret_cast<jlong>(s);
}

JNI_FN(void, nativeFreeSession)(JNIEnv *, jobject, jlong handle) { delete as_session(handle); }

JNI_FN(void, nativeCancel)(JNIEnv *, jobject, jlong handle) { as_session(handle)->cancel.store(true); }

JNI_FN(void, nativeReset)(JNIEnv *, jobject, jlong handle) {
    Session * s = as_session(handle);
    s->cancel.store(false);
    s->n_past = 0;
    if (llama_memory_t memory = llama_get_memory(s->ctx)) llama_memory_clear(memory, true);
    if (s->sampler) llama_sampler_reset(s->sampler);
}

// A file without a word list would make llama.cpp stop the whole app.
bool has_words(JNIEnv * env, const llama_vocab * vocab) {
    if (llama_vocab_type(vocab) != LLAMA_VOCAB_TYPE_NONE) return true;
    throw_state(env, "This model has no word list. Use the search model to turn text into tokens");
    return false;
}

JNI_FN(jintArray, nativeTokenize)(JNIEnv * env, jobject, jlong model, jbyteArray text,
                                  jboolean add_special, jboolean parse_special) {
    const llama_vocab * vocab = llama_model_get_vocab(as_model(model));
    if (!has_words(env, vocab)) return nullptr;
    const std::string input = to_string(env, text);
    const auto length = static_cast<int32_t>(input.size());
    std::vector<llama_token> tokens(input.size() + 8);
    int32_t n = llama_tokenize(vocab, input.c_str(), length, tokens.data(),
                               static_cast<int32_t>(tokens.size()), add_special, parse_special);
    if (n < 0) {
        if (n == INT32_MIN) {
            throw_state(env, "The text is too long to tokenize");
            return nullptr;
        }
        tokens.resize(static_cast<size_t>(-n));
        n = llama_tokenize(vocab, input.c_str(), length, tokens.data(),
                           static_cast<int32_t>(tokens.size()), add_special, parse_special);
    }
    jintArray out = env->NewIntArray(std::max(n, 0));
    if (out && n > 0) env->SetIntArrayRegion(out, 0, n, tokens.data());
    return out;
}

// Returns raw bytes. One character can be split across several tokens, so the caller must
// collect bytes before decoding them as UTF-8.
JNI_FN(jbyteArray, nativeTokenBytes)(JNIEnv * env, jobject, jlong model, jint token) {
    const llama_vocab * vocab = llama_model_get_vocab(as_model(model));
    if (!has_words(env, vocab)) return nullptr;
    std::string piece(64, '\0');
    int32_t n = llama_token_to_piece(vocab, token, &piece[0], static_cast<int32_t>(piece.size()), 0, false);
    if (n < 0) {
        piece.resize(static_cast<size_t>(-n));
        n = llama_token_to_piece(vocab, token, &piece[0], static_cast<int32_t>(piece.size()), 0, false);
    }
    return to_bytes(env, piece.data(), static_cast<size_t>(std::max(n, 0)));
}

// Reads tokens into the context. Returns false if the work was cancelled.
JNI_FN(jboolean, nativeDecode)(JNIEnv * env, jobject, jlong handle, jintArray token_array) {
    Session * s = as_session(handle);
    const std::vector<llama_token> tokens = to_tokens(env, token_array);
    const int total = static_cast<int>(tokens.size());
    if (s->n_past + total > static_cast<int>(llama_n_ctx(s->ctx))) {
        throw_state(env, "The text does not fit in the model context");
        return JNI_FALSE;
    }
    for (int start = 0; start < total; start += s->n_batch) {
        if (s->cancel.load()) return JNI_FALSE;
        const int n = std::min(s->n_batch, total - start);
        if (!fill_batch(s, tokens.data() + start, n, s->n_past, false)) {
            throw_state(env, "The batch was rejected");
            return JNI_FALSE;
        }
        const int32_t status = llama_process(s->ctx, LLAMA_PROCESS_TYPE_DECODE, s->batch);
        if (status == 2) return JNI_FALSE; // aborted through the callback
        if (status != 0) {
            throw_state(env, "Decoding failed with status " + std::to_string(status));
            return JNI_FALSE;
        }
        s->n_past += n;
    }
    return JNI_TRUE;
}

// Returns the next token, or -1 at the end of the answer.
JNI_FN(jint, nativeSample)(JNIEnv *, jobject, jlong handle) {
    Session * s = as_session(handle);
    const llama_token token = llama_sampler_sample(s->sampler, s->ctx, -1);
    return llama_vocab_is_eog(s->vocab, token) ? -1 : token;
}

// With pooling: one vector (length 1 for a reranker score per class).
// Without pooling: one vector per token, concatenated.
JNI_FN(jfloatArray, nativeEmbed)(JNIEnv * env, jobject, jlong handle, jintArray token_array, jboolean unit_length) {
    Session * s = as_session(handle);
    const std::vector<llama_token> tokens = to_tokens(env, token_array);
    const int n = static_cast<int>(tokens.size());
    if (n == 0 || n > s->n_batch) {
        throw_state(env, "An encoder input needs 1 to " + std::to_string(s->n_batch) + " tokens, got " + std::to_string(n));
        return nullptr;
    }
    if (llama_memory_t memory = llama_get_memory(s->ctx)) llama_memory_clear(memory, true);
    if (!fill_batch(s, tokens.data(), n, 0, true) ||
        llama_process(s->ctx, LLAMA_PROCESS_TYPE_DECODE, s->batch) != 0) {
        throw_state(env, "Encoding failed");
        return nullptr;
    }

    const enum llama_pooling_type pooling = llama_pooling_type(s->ctx);
    std::vector<float> out;
    if (pooling == LLAMA_POOLING_TYPE_NONE) {
        out.reserve(static_cast<size_t>(n) * s->n_embd);
        for (int i = 0; i < n; ++i) {
            const float * row = llama_get_embeddings_ith(s->ctx, i);
            if (!row) {
                throw_state(env, "A token vector is missing");
                return nullptr;
            }
            out.insert(out.end(), row, row + s->n_embd);
        }
    } else {
        const int size = pooling == LLAMA_POOLING_TYPE_RANK
                ? static_cast<int>(llama_model_n_cls_out(llama_get_model(s->ctx)))
                : s->n_embd;
        const float * row = llama_get_embeddings_seq(s->ctx, 0);
        if (!row) {
            throw_state(env, "The text vector is missing");
            return nullptr;
        }
        out.assign(row, row + size);
        if (unit_length && pooling != LLAMA_POOLING_TYPE_RANK) normalize(out.data(), size);
    }
    jfloatArray result = env->NewFloatArray(static_cast<jsize>(out.size()));
    if (result) env->SetFloatArrayRegion(result, 0, static_cast<jsize>(out.size()), out.data());
    return result;
}
