    .section .rodata
    .global ai_weights_start, ai_weights_end
    .global corpus_start, corpus_end
    .align 16
ai_weights_start:
    .incbin "ai-core/weights_int8.bin"
ai_weights_end:
    .align 16
corpus_start:
    .incbin "build/corpus.bin"
corpus_end:
