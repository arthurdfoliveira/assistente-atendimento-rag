"""Corta o texto nos pedaços que o modelo de embedding entende.

O arquivo do modelo vem no formato da biblioteca `tokenizers`, que ocupa uns 290 MB de
memória com este vocabulário: mais do que o próprio modelo, e metade de uma hospedagem
gratuita. O sentencepiece faz o mesmo corte com uns 50 MB. Aqui o vocabulário é convertido
uma vez e guardado; um teste confere que o corte não mudou.
"""

import base64
import json
import os
from pathlib import Path
from typing import Any

from sentencepiece import SentencePieceProcessor

START, PADDING, END, UNKNOWN = 0, 1, 2, 3
CONTROL = {"<s>", "<pad>", "</s>", "<mask>"}


def load_tokenizer(source: Path, target: Path) -> SentencePieceProcessor:
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        # Grava ao lado e troca o nome no fim: outro processo nunca lê um arquivo pela metade
        partial = target.with_suffix(f".{os.getpid()}")
        partial.write_bytes(convert(source))
        partial.replace(target)
    return SentencePieceProcessor(model_file=str(target))


def convert(source: Path) -> bytes:
    # Só na conversão, que roda uma vez: não vale ocupar memória no resto do tempo
    from sentencepiece import sentencepiece_model_pb2

    # Classes criadas em tempo de execução: o mypy não as enxerga
    proto: Any = sentencepiece_model_pb2
    data: dict[str, Any] = json.loads(source.read_text(encoding="utf-8"))
    model: Any = proto.ModelProto()
    kinds = proto.ModelProto.SentencePiece
    for piece, score in data["model"]["vocab"]:
        kind = kinds.CONTROL if piece in CONTROL else kinds.NORMAL
        model.pieces.add(piece=piece, score=score, type=kinds.UNKNOWN if piece == "<unk>" else kind)

    trainer = model.trainer_spec
    trainer.model_type = proto.TrainerSpec.UNIGRAM
    trainer.vocab_size = len(model.pieces)
    trainer.bos_id, trainer.pad_id, trainer.eos_id, trainer.unk_id = START, PADDING, END, UNKNOWN

    normalizer = model.normalizer_spec
    normalizer.precompiled_charsmap = base64.b64decode(data["normalizer"]["precompiled_charsmap"])
    normalizer.add_dummy_prefix = True
    normalizer.remove_extra_whitespaces = True
    normalizer.escape_whitespaces = True
    result: bytes = model.SerializeToString()
    return result
