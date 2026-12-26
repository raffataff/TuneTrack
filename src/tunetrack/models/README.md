# Models of the chord reader

Used by `chordbeat.py`, only when `onnxruntime` is installed (`uv sync --inexact --extra chords`).

| File | What | From | Licence |
|---|---|---|---|
| `beats.onnx` | beats and bar lines: *Beat This!*, checkpoint `small0` | github.com/CPJKU/beat_this (Foscarin, Schlüter, Widmer, ISMIR 2024) | MIT, `LICENSE-beat_this.txt` |
| `chords.onnx` | 170 chords: *BTC*, large vocabulary | github.com/jayg996/BTC-ISMIR19 (Park et al., ISMIR 2019) | MIT, `LICENSE-BTC.txt` |

Changed from the originals: exported from PyTorch to ONNX with a fixed input size, the chord model's input scaling built in
and its output as odds, weights stored at half precision (results differ from PyTorch by under 0.004).
