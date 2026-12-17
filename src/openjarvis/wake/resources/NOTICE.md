# Third-party models in this folder

- `melspectrogram.onnx` and `embedding_model.onnx` come from
  [openWakeWord](https://github.com/dscripka/openWakeWord) 0.4.0 by David
  Scripka, under the Apache License 2.0. The embedding model is a conversion
  of Google's [speech_embedding](https://www.kaggle.com/models/google/speech-embedding)
  model, also under the Apache License 2.0.
- `hey_alfred.onnx` was trained for this project on openWakeWord-style
  features. Its training data was synthetic speech (Piper's
  `en_US-libritts_r-medium` voice, built on LibriTTS-R, CC BY 4.0; Kokoro voices, Apache-2.0) plus
  openWakeWord's precomputed negative features (ACAV100M-derived), which
  are licensed **CC BY-NC-SA 4.0**. Because of that, treat
  `hey_alfred.onnx` as licensed CC BY-NC-SA 4.0 too: fine for personal and
  family use, not for selling. To ship it in a commercial product, retrain
  it without those features.

Apache License 2.0: https://www.apache.org/licenses/LICENSE-2.0
