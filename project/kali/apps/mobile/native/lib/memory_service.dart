import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';

class KaliMemory {
  const KaliMemory({required this.id, required this.content, required this.createdAt, required this.updatedAt});
  final String id;
  final String content;
  final DateTime createdAt;
  final DateTime updatedAt;
  Map<String, Object?> toJson() => {'id': id, 'content': content, 'createdAt': createdAt.toIso8601String(), 'updatedAt': updatedAt.toIso8601String()};
  factory KaliMemory.fromJson(Map<String, dynamic> json) => KaliMemory(
    id: json['id'] as String, content: json['content'] as String,
    createdAt: DateTime.parse(json['createdAt'] as String), updatedAt: DateTime.parse(json['updatedAt'] as String));
  KaliMemory copyWith({String? content, DateTime? updatedAt}) => KaliMemory(
    id: id, content: content ?? this.content, createdAt: createdAt, updatedAt: updatedAt ?? this.updatedAt);
}

class KaliMemoryService {
  KaliMemoryService._();
  static final instance = KaliMemoryService._();
  static const _storageKey = 'kali_user_memory_v1';
  static const maxMemories = 50;
  static const minContentLength = 3;
  static const maxContentLength = 500;

  Future<List<KaliMemory>> list() async {
    final raw = (await SharedPreferences.getInstance()).getString(_storageKey);
    if (raw == null) return [];
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! List) return [];
      final items = decoded.whereType<Map>().map((item) => KaliMemory.fromJson(Map<String, dynamic>.from(item))).toList(growable: true);
      items.sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
      return items;
    } catch (_) { return []; }
  }

  Future<KaliMemory> add(String content) async {
    final clean = content.trim();
    if (clean.length < minContentLength) throw ArgumentError('Memory must contain at least 3 characters.');
    if (clean.length > maxContentLength) throw ArgumentError('Keep each memory under 500 characters.');
    final items = await list();
    if (items.length >= maxMemories) throw StateError('KALI memory is full. Review or delete an existing memory first.');
    final now = DateTime.now();
    final memory = KaliMemory(id: now.microsecondsSinceEpoch.toString(), content: clean, createdAt: now, updatedAt: now);
    items.add(memory);
    await _save(items);
    return memory;
  }

  Future<void> update(String id, String content) async {
    final clean = content.trim();
    if (clean.length < minContentLength) throw ArgumentError('Memory must contain at least 3 characters.');
    if (clean.length > maxContentLength) throw ArgumentError('Keep each memory under 500 characters.');
    final items = await list();
    final index = items.indexWhere((item) => item.id == id);
    if (index < 0) throw StateError('That memory no longer exists.');
    items[index] = items[index].copyWith(content: clean, updatedAt: DateTime.now());
    await _save(items);
  }

  Future<void> delete(String id) async {
    final items = await list();
    items.removeWhere((item) => item.id == id);
    await _save(items);
  }

  Future<void> clear() async {
    await (await SharedPreferences.getInstance()).remove(_storageKey);
  }

  Future<void> _save(List<KaliMemory> items) async {
    await (await SharedPreferences.getInstance()).setString(_storageKey, jsonEncode(items.map((item) => item.toJson()).toList()));
  }

  static String? memoryFromCommand(String input) {
    final match = RegExp(r'^(?:hey[,\s]+)?(?:kali[,\s]+)?(?:please\s+)?(?:remember(?:\s+that)?|save\s+(?:this|that))[:,]?\s+(.+)$', caseSensitive: false).firstMatch(input.trim());
    final content = match?.group(1)?.trim().replaceFirst(RegExp(r'^[:,-]\s*'), '');
    if (content == null || content.isEmpty) return null;
    return content;
  }
}
