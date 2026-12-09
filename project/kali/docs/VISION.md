# KALI Vision

## Current capabilities

The mobile Vision screen captures a still image with the device camera and processes it on-device with ML Kit:

- Printed-text recognition (Latin script).
- General image labeling for common objects and scene categories, with confidence scores.
- Single-photo object detection with approximate bounding boxes and available category labels.
- Image preview and copyable OCR text.

Image labels are model predictions, not guaranteed identifications. Image labeling describes the overall image and may return broad categories. The separate object detector can draw approximate boxes around objects in a still photo, but its labels are not guaranteed and may be broad or incorrect. Neither feature identifies a specific person or guarantees exact product/model identification. Object detection currently runs once per captured photo; it does not track objects in a live camera feed.

## Privacy and performance

- Camera capture starts only after the user taps the scan action.
- The selected still image is processed locally by the native ML Kit APIs; KALI does not upload it to the control plane.
- Capture dimensions are limited to 1600 px and image quality is reduced to keep processing and memory use reasonable on mid-range phones.
- The app releases the OCR, image-labeling, and object-detection clients when the screen is disposed.
- Image labeling and OCR are separate from live video processing; no always-on camera is used.

## Platform notes

The Flutter ML Kit plugins bridge to native Android/iOS APIs. The current Android CI build is the authoritative check for dependency and APK compatibility. Real-device verification is still required for camera permission behavior, model availability, recognition quality, memory use, and performance on the Galaxy A31 class of device.

## Not implemented yet

- Live camera streaming or continuous object tracking.
- Custom object classes or user-trained models.
- Automatic scene descriptions from a generative vision model.
