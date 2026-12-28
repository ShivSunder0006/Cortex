"""Removes the word list from the answer model's file, because the search model's file has the same one.

    python -m cortex_ml.export.share_words --words runs/core/granite-q4.gguf \\
        --model runs/core/cortex-answer-q6.gguf --out runs/core/cortex-answer-q6-shared.gguf

Without `--model` it writes the word list alone, for the app (decision 0011):

    python -m cortex_ml.export.share_words --words runs/core/granite-q4.gguf --out runs/core/core-words.gguf

Stops if the two lists differ in any way. No weight is changed. The app then has to turn text into pieces with
the search model, for both models.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cortex_ml.export.encoder_to_gguf import LLAMA_CPP


def words_of(reader) -> dict:
    return {n: f.contents() for n, f in reader.fields.items() if n.startswith("tokenizer.")}


def share_words(words: Path, source: Path, target: Path) -> None:
    sys.path.insert(0, str(LLAMA_CPP / "gguf-py"))
    import gguf

    reader = gguf.GGUFReader(source)
    own = words_of(reader)
    if own != words_of(gguf.GGUFReader(words)):
        raise ValueError(f"{source.name} and {words.name} have different word lists")
    arch = reader.fields["general.architecture"].contents()
    writer = gguf.GGUFWriter(target, arch=arch, endianess=reader.endianess)
    size = f"{arch}.vocab_size"
    for field in reader.fields.values():
        if (
            field.name in own
            or field.name.startswith("GGUF.")
            or field.name in ("general.architecture", size)
        ):
            continue
        kind = field.types[-1] if field.types[0] == gguf.GGUFValueType.ARRAY else None
        writer.add_key_value(field.name, field.contents(), field.types[0], sub_type=kind)
    # llama.cpp takes the number of pieces from here when there is no list.
    writer.add_vocab_size(len(own["tokenizer.ggml.tokens"]))
    writer.add_tokenizer_model("no_vocab")
    for t in reader.tensors:
        writer.add_tensor_info(t.name, t.data.shape, t.data.dtype, t.data.nbytes, t.tensor_type)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_ti_data_to_file()
    for t in reader.tensors:
        writer.write_tensor_data(t.data)
    writer.close()


def words_only(source: Path, target: Path) -> None:
    """A model file with the word list and no weights."""
    sys.path.insert(0, str(LLAMA_CPP / "gguf-py"))
    import gguf

    reader = gguf.GGUFReader(source)
    arch = reader.fields["general.architecture"].contents()
    writer = gguf.GGUFWriter(target, arch=arch, endianess=reader.endianess)
    for field in reader.fields.values():
        # The sizes stay, because llama.cpp reads them before the list. They take a few hundred bytes.
        if field.name.startswith(("tokenizer.", f"{arch}.")):
            kind = field.types[-1] if field.types[0] == gguf.GGUFValueType.ARRAY else None
            writer.add_key_value(field.name, field.contents(), field.types[0], sub_type=kind)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--words", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not args.model:
        words_only(args.words, args.out)
        print(f"{args.out}: {args.out.stat().st_size / 1e6:.2f} MB")
        return
    share_words(args.words, args.model, args.out)
    print(
        f"{args.out}: {args.out.stat().st_size / 1e6:.2f} MB, before {args.model.stat().st_size / 1e6:.2f} MB"
    )


if __name__ == "__main__":
    main()
