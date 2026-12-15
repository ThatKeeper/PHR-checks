# OCR en el navegador (escáner)

- `tesseract.min.js`, `worker.min.js`: tesseract.js 7.0.0 (Apache-2.0).
- `core/*.wasm.js`: tesseract.js-core 7.0.0 (Apache-2.0), variantes LSTM (normal, SIMD y relaxed-SIMD).
- `lang/spa.traineddata.gz`: datos de español «4.0.0_best_int» de @tesseract.js-data/spa (Apache-2.0, Tesseract OCR).

Todo se sirve desde la propia aplicación: las imágenes de los documentos nunca salen hacia un servicio externo.
Actualizar: `npm pack tesseract.js tesseract.js-core @tesseract.js-data/spa` y copiar los mismos archivos.
