# corpus.txt (split for GitHub upload)

`corpus.txt` (2,614,750 bytes, SHA-256 cc123e1eba477cf5e184de3ba7f0c8eeb396fd5f67c3be7b4178100f72dd829e) exceeded the
upload size limit of the tool used to publish this repo, so it is stored in
4 parts: `corpus.part1.txt` … `corpus.part4.txt`.

Reassemble (byte-identical):

    cat corpus.part1.txt corpus.part2.txt corpus.part3.txt corpus.part4.txt > corpus.txt

`make_corpus.py` generates a corpus of this kind but regeneration is not
byte-identical to the original.

Note: three framebuffer test images (`vcomputer/tests/aios-fb.ppm`,
`aios-fb-shell.ppm`, `demo-fb.ppm`) were omitted from the GitHub upload:
verified 100% black / single-colour blank frames ("blank until first blit
completes", per the vcomputer README), so omitting them loses nothing.
Binary artefacts (weights, checkpoints, PNGs, zips) are likewise not in
this Git snapshot.
