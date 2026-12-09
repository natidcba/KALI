// ignore_for_file: deprecated_member_use

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_mlkit_text_recognition/google_mlkit_text_recognition.dart';
import 'package:google_mlkit_image_labeling/google_mlkit_image_labeling.dart';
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
  File? _image;
  String _recognizedText = '';
  List<ImageLabel> _labels = [];
  String _status = 'Capture a page, sign, label or document to read its text.';
  bool _busy = false;

  Future<void> _scan() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _status = 'Opening camera…';
      _recognizedText = '';
      _labels = [];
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
      try {
        labels = await _imageLabeler.processImage(inputImage);
      } catch (_) {
        // OCR remains useful even if the image-labeling model is unavailable.
      }
      if (!mounted) return;
      setState(() {
        _recognizedText = result.text.trim();
        _labels = labels;
        _status = _recognizedText.isEmpty && _labels.isEmpty
            ? 'No text or recognizable objects found. Try better lighting and hold the camera steady.'
            : 'Image analyzed on this device. Nothing was uploaded.';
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
                child: Image.file(
                  _image!,
                  height: 230,
                  fit: BoxFit.cover,
                  errorBuilder: (_, __, ___) => const SizedBox(
                    height: 120,
                    child: Center(child: Text('Image preview unavailable')),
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
