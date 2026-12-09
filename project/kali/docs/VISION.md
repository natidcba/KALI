# KALI Vision

## Current capabilities

The mobile Vision screen captures a still image with the device camera and processes it on-device with ML Kit:

- Printed-text recognition (Latin script).
- General image labeling for common objects and scene categories, with confidence scores.
- Image preview and copyable OCR text.

Image labels are model predictions, not guaranteed identifications. The base image-labeling mode describes the overall image; it does not draw bounding boxes around each object or track objects in a live camera feed. It may return broad categories rather than an exact product, model, or identity.

## Privacy and performance

- Camera capture starts only after the user taps the scan action.
- The selected still image is processed locally by the native ML Kit APIs; KALI does not upload it to the control plane.
- Capture dimensions are limited to 1600 px and image quality is reduced to keep processing and memory use reasonable on mid-range phones.
- The app releases the OCR and image-labeling recognizers when the screen is disposed.
- Image labeling and OCR are separate from live video processing; no always-on camera is used.

## Platform notes

The Flutter ML Kit plugins bridge to native Android/iOS APIs. The current Android CI build is the authoritative check for dependency and APK compatibility. Real-device verification is still required for camera permission behavior, model availability, recognition quality, memory use, and performance on the Galaxy A31 class of device.

## Not implemented yet

- Live camera streaming or continuous object tracking.
- Bounding boxes for individual objects.
- Custom object classes or user-trained models.
- Automatic scene descriptions from a generative vision model.
