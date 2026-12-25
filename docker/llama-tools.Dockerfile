# Desktop llama.cpp tools at exactly the version the app uses. Smart App Control on the development
# laptop blocks unsigned Windows programs, so these run in a container.
#
#   docker build -t cortex-llama-tools -f docker/llama-tools.Dockerfile third_party/llama.cpp
FROM debian:trixie-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake ninja-build
COPY . /src
RUN cmake -S /src -B /build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
        -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
        -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
    && cmake --build /build -j 5 --target llama-server llama-quantize llama-tokenize llama-perplexity

FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY --from=build /build/bin/ /usr/local/bin/
