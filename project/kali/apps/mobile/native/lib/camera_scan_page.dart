// ignore_for_file: deprecated_member_use

import 'dart:io';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_mlkit_text_recognition/google_mlkit_text_recognition.dart';
import 'package:google_mlkit_image_labeling/google_mlkit_image_labeling.dart';
import 'package:google_mlkit_object_detection/google_mlkit_object_detection.dart';
import 'package:image_picker/image_picker.dart';

const _scanGold = Color(0xFFD6AE55);
const _scanBackground = Color(0xFF090A0D);
const _scanSurface = Color(0xFF15171C);

class KaliCameraScanPage extends StatefulWidget {
  const KaliCameraScanPage({super.key});

  @override
  State<KaliCameraScanPage> createState() => _KaliCameraScanPageState();
}

class _KaliCameraScanPageState extends State<KaliCameraScanPage> {
  final ImagePicker _picker = ImagePicker();
  final TextRecognizer _recognizer =
      TextRecognizer(script: TextRecognitionScript.latin);
  final ImageLabeler _imageLabeler = ImageLabeler(
    options: ImageLabelerOptions(confidenceThreshold: 0.55),
  );
  final ObjectDetector _objectDetector = ObjectDetector(
    options: ObjectDetectorOptions(
      mode: DetectionMode.single,
      classifyObjects: true,
      multipleObjects: true,
    ),
  );
  File? _image;
  String _recognizedText = '';
  List<ImageLabel> _labels = [];
  List<DetectedObject> _objects = [];
  Size? _imageSize;
  String _status = 'Capture a page, sign, label or document to read its text.';
  bool _busy = false;

  Future<void> _scan() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _status = 'Opening camera…';
      _recognizedText = '';
      _labels = [];
      _objects = [];
      _imageSize = null;
    });
    try {
      final photo = await _picker.pickImage(
        source: ImageSource.camera,
        imageQuality: 75,
        maxWidth: 1600,
        maxHeight: 1600,
      );
      if (photo == null) {
        if (mounted) setState(() => _status = 'Capture cancelled.');
        return;
      }
      final file = File(photo.path);
      if (mounted) {
        setState(() {
          _image = file;
          _status = 'Reading text on this device…';
        });
      }
      final inputImage = InputImage.fromFilePath(photo.path);
      final result = await _recognizer.processImage(inputImage);
      List<ImageLabel> labels = [];
      List<DetectedObject> objects = [];
      Size? imageSize;
      try {
        labels = await _imageLabeler.processImage(inputImage);
      } catch (_) {
        // OCR and object detection remain useful if image labeling is unavailable.
      }
      try {
        objects = await _objectDetector.processImage(inputImage);
        final codec = await ui.instantiateImageCodec(await file.readAsBytes());
        final frame = await codec.getNextFrame();
        imageSize = Size(frame.image.width.toDouble(), frame.image.height.toDouble());
        frame.image.dispose();
        codec.dispose();
      } catch (_) {
        // Keep OCR and image labels available if object detection is unavailable.
      }
      if (!mounted) return;
      setState(() {
        _recognizedText = result.text.trim();
        _labels = labels;
        _objects = objects;
        _imageSize = imageSize;
        _status = _recognizedText.isEmpty && _labels.isEmpty && _objects.isEmpty
            ? 'No text or recognizable objects found. Try better lighting and hold the camera steady.'
            : 'Image analyzed on this device. ${_objects.length} object(s) detected. Nothing was uploaded.';
      });
    } catch (error) {
      if (mounted) {
        setState(() => _status =
            'Camera or text recognition is unavailable: $error');
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _copyText() async {
    if (_recognizedText.isEmpty) return;
    await Clipboard.setData(ClipboardData(text: _recognizedText));
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Scanned text copied.')),
      );
    }
  }

  @override
  void dispose() {
    _recognizer.close();
    _imageLabeler.close();
    _objectDetector.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _scanBackground,
      appBar: AppBar(
        title: const Text('KALI VISION'),
        backgroundColor: _scanBackground,
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(20),
              decoration: BoxDecoration(
                color: _scanSurface,
                borderRadius: BorderRadius.circular(22),
                border: Border.all(color: _scanGold.withValues(alpha: 0.24)),
              ),
              child: const Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.document_scanner_rounded,
                      color: _scanGold, size: 30),
                  SizedBox(height: 14),
                  Text(
                    'Scan and read',
                    style: TextStyle(fontSize: 21, fontWeight: FontWeight.w700),
                  ),
                  SizedBox(height: 8),
                  Text(
                    'KALI can read printed text and recognize common image categories on this device. Results are suggestions, not guaranteed identifications.',
                    style: TextStyle(color: Colors.white70, height: 1.5),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 16),
            if (_image != null)
              ClipRRect(
                borderRadius: BorderRadius.circular(18),
                child: _imageSize == null
                    ? Image.file(_image!, height: 230, fit: BoxFit.contain)
                    : AspectRatio(
                        aspectRatio: _imageSize!.width / _imageSize!.height,
                        child: Stack(
                          fit: StackFit.expand,
                          children: [
                            Image.file(_image!, fit: BoxFit.fill),
                            CustomPaint(
                              painter: _DetectionPainter(
                                objects: _objects,
                                imageSize: _imageSize!,
                              ),
                            ),
                          ],
                        ),
                      ),
              ),
            if (_image != null) const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: _busy ? null : _scan,
              icon: _busy
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.camera_alt_rounded),
              label: Text(_busy ? 'Scanning…' : 'Open camera and scan'),
            ),
            const SizedBox(height: 12),
            Text(_status,
                style: const TextStyle(color: Colors.white70, height: 1.45)),
            if (_objects.isNotEmpty) ...[
              const SizedBox(height: 18),
              Container(
                padding: const EdgeInsets.all(18),
                decoration: BoxDecoration(
                  color: _scanSurface,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: _scanGold.withValues(alpha: 0.28)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Objects detected · ${_objects.length}',
                        style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                    const SizedBox(height: 8),
                    for (final object in _objects.take(8))
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 5),
                        child: Row(
                          children: [
                            Expanded(
                              child: Text(object.labels.isEmpty
                                  ? 'Unclassified object'
                                  : object.labels.map((label) => label.text).join(', ')),
                            ),
                            Text(
                              '${object.boundingBox.width.round()} × ${object.boundingBox.height.round()} px',
                              style: const TextStyle(color: _scanGold, fontSize: 11),
                            ),
                          ],
                        ),
                      ),
                    const SizedBox(height: 6),
                    const Text(
                      'Boxes are approximate model detections. Labels may be broad or incorrect; this is a single-photo scan, not live tracking.',
                      style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.4),
                    ),
                  ],
                ),
              ),
            ],
            if (_labels.isNotEmpty) ...[
              const SizedBox(height: 18),
              Container(
                padding: const EdgeInsets.all(18),
                decoration: BoxDecoration(
                  color: _scanSurface,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: Colors.white12),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('What KALI recognizes',
                        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                    const SizedBox(height: 10),
                    for (final label in _labels.take(6))
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 5),
                        child: Row(
                          children: [
                            Expanded(child: Text(label.label)),
                            Text('${(label.confidence * 100).round()}%',
                                style: const TextStyle(color: _scanGold, fontWeight: FontWeight.w600)),
                          ],
                        ),
                      ),
                    const SizedBox(height: 6),
                    const Text(
                      'These are model predictions, not guaranteed identifications. This mode labels the overall image and does not draw boxes around individual objects.',
                      style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.4),
                    ),
                  ],
                ),
              ),
            ],
            if (_recognizedText.isNotEmpty) ...[
              const SizedBox(height: 18),
              Container(
                padding: const EdgeInsets.all(18),
                decoration: BoxDecoration(
                  color: _scanSurface,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: Colors.white12),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const Expanded(
                          child: Text('Recognized text',
                              style: TextStyle(
                                  fontWeight: FontWeight.w700, fontSize: 16)),
                        ),
                        IconButton(
                          tooltip: 'Copy text',
                          onPressed: _copyText,
                          icon: const Icon(Icons.copy_rounded,
                              color: _scanGold),
                        ),
                      ],
                    ),
                    SelectableText(
                      _recognizedText,
                      style: const TextStyle(height: 1.55),
                    ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _DetectionPainter extends CustomPainter {
  const _DetectionPainter({required this.objects, required this.imageSize});

  final List<DetectedObject> objects;
  final Size imageSize;

  @override
  void paint(Canvas canvas, Size size) {
    if (imageSize.width <= 0 || imageSize.height <= 0) return;
    final scaleX = size.width / imageSize.width;
    final scaleY = size.height / imageSize.height;
    final boxPaint = Paint()
      ..color = _scanGold
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.2;
    final fillPaint = Paint()
      ..color = _scanBackground.withValues(alpha: 0.78)
      ..style = PaintingStyle.fill;
    for (final object in objects) {
      final source = object.boundingBox;
      final rect = Rect.fromLTRB(
        source.left * scaleX,
        source.top * scaleY,
        source.right * scaleX,
        source.bottom * scaleY,
      );
      canvas.drawRect(rect, boxPaint);
      final label = object.labels.isEmpty ? 'Object' : object.labels.first.text;
      final textPainter = TextPainter(
        text: TextSpan(
          text: label,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 11,
            fontWeight: FontWeight.w600,
          ),
        ),
        textDirection: TextDirection.ltr,
        maxLines: 1,
        ellipsis: '…',
      )..layout(maxWidth: math.max(60.0, rect.width));
      final tag = Rect.fromLTWH(
        rect.left,
        math.max(0.0, rect.top - textPainter.height - 5).toDouble(),
        textPainter.width + 10,
        textPainter.height + 5,
      );
      canvas.drawRRect(
        RRect.fromRectAndRadius(tag, const Radius.circular(4)),
        fillPaint,
      );
      textPainter.paint(canvas, Offset(tag.left + 5, tag.top + 2));
    }
  }

  @override
  bool shouldRepaint(covariant _DetectionPainter oldDelegate) =>
      oldDelegate.objects != objects || oldDelegate.imageSize != imageSize;
}
