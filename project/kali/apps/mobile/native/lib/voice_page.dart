import 'dart:async';

// ignore_for_file: deprecated_member_use

import 'package:flutter/material.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:speech_to_text/speech_to_text.dart' as stt;

import 'assistant_preferences.dart';
import 'conversation_session_store.dart';
import 'conversation_command.dart';
import 'conversation_history_page.dart';
import 'memory_service.dart';
import 'phone_action_service.dart';
import 'protocol/api_client.dart';
import 'protocol/ed25519_signer.dart';
import 'protocol/phone_profile_store.dart';
import 'reminder_command_parser.dart';
import 'reminder_service.dart';

const _voiceGold = Color(0xFFD6AE55);
const _voiceBg = Color(0xFF090A0D);
const _voiceSurface = Color(0xFF15171C);

class KaliVoicePage extends StatefulWidget {
  const KaliVoicePage({super.key});

  @override
  State<KaliVoicePage> createState() => _KaliVoicePageState();
}

class _KaliVoicePageState extends State<KaliVoicePage> {
  final stt.SpeechToText _speech = stt.SpeechToText();
  final FlutterTts _tts = FlutterTts();
  final TextEditingController _text = TextEditingController();
  bool _available = false;
  bool _listening = false;
  bool _speaking = false;
  String _status = 'Voice is off until you start it.';
  String _transcript = '';
  List<Map> _voices = [];
  String? _selectedVoice;
  final KaliPhoneProfileStore _profileStore = KaliPhoneProfileStore();
  final KaliDeviceKeyStore _keyStore = KaliDeviceKeyStore();
  KaliApiClient? _api;
  String? _agentId;
  String? _conversationId;
  String _reply = '';
  bool _chatBusy = false;
  bool _autoSubmittedSpeech = false;
  String _assistantName = KaliAssistantPreferences.defaultName;
  String _wakePhrase = KaliAssistantPreferences.defaultWakePhrase;
  String _wakeGreeting = KaliAssistantPreferences.defaultGreeting;
  final KaliPhoneActionService _phoneActions = KaliPhoneActionService();

  @override
  void initState() {
    super.initState();
    _loadAssistantIdentity();
    _initialize();
  }

  Future<void> _loadAssistantIdentity() async {
    final values = await Future.wait([
      KaliAssistantPreferences.name(),
      KaliAssistantPreferences.wakePhrase(),
      KaliAssistantPreferences.greeting(),
    ]);
    if (mounted) setState(() {
      _assistantName = values[0];
      _wakePhrase = values[1];
      _wakeGreeting = values[2];
    });
  }

  Future<void> _initialize() async {
    try {
      final available = await _speech.initialize(
        onStatus: (status) {
          if (!mounted) return;
          setState(() {
            _listening = _speech.isListening;
            _status = _listening ? 'Listening…' : status == 'done' ? 'Ready when you are.' : status;
          });
        },
        onError: (error) {
          if (!mounted) return;
          setState(() {
            _listening = false;
            _status = 'Speech recognition: ${error.errorMsg}';
          });
        },
      );
      await _tts.setLanguage('en-US');
      await _tts.awaitSpeakCompletion(true);
      await _tts.setSpeechRate(0.46);
      await _tts.setPitch(1.08);
      await _tts.setVolume(1.0);
      final voices = await _tts.getVoices;
      if (!mounted) return;
      final availableVoices = (voices as List)
          .whereType<Map>()
          .where((v) => (v['locale']?.toString() ?? '').toLowerCase().startsWith('en'))
          .toList();
      final feminine = availableVoices.where((v) {
        final name = (v['name']?.toString() ?? '').toLowerCase();
        return name.contains('female') || name.contains('woman') ||
            name.contains('zira') || name.contains('samantha') ||
            name.contains('jenny') || name.contains('aria') ||
            name.contains('sara') || name.contains('hazel');
      }).toList();
      if (feminine.isNotEmpty) {
        await _tts.setVoice(Map<String, String>.from(feminine.first.map(
          (key, value) => MapEntry(key.toString(), value.toString()),
        )));
      }
      if (!mounted) return;
      setState(() {
        _available = available;
        _voices = availableVoices;
        if (feminine.isNotEmpty) _selectedVoice = _voiceId(feminine.first);
        _status = available
            ? 'Ready. Tap the microphone and speak.'
            : 'Speech recognition is unavailable on this device.';
      });
      unawaited(_initializeChat());
    } catch (error) {
      if (mounted) setState(() => _status = 'Voice setup failed: $error');
    }
  }

  Future<void> _initializeChat() async {
    try {
      final profile = await _profileStore.load();
      if (profile != null) {
        _conversationId = await KaliConversationSessionStore.load(
          serverUrl: profile.serverUrl,
          deviceId: profile.deviceId,
        );
      }
      if (profile == null) {
        if (mounted) setState(() => _status = 'Voice ready. Pair a computer to enable KALI chat.');
        return;
      }
      final signer = await _keyStore.load();
      if (signer == null) return;
      final api = KaliApiClient(
        baseUrl: profile.serverUrl,
        signer: signer,
        deviceId: profile.deviceId,
      );
      final result = await api.devices();
      result.throwIfError();
      final raw = result.body['devices'];
      if (raw is! List) throw const FormatException('Invalid paired-device response.');
      final devices = raw.whereType<Map>().toList(growable: false);
      if (devices.isEmpty) {
        api.close();
        if (mounted) setState(() => _status = 'Voice ready. Pair a computer to enable KALI chat.');
        return;
      }
      _api?.close();
      _api = api;
      _agentId = devices.first['id']?.toString();
      if (_agentId == null || _agentId!.isEmpty) {
        api.close();
        _api = null;
        throw const FormatException('The paired computer has no valid device ID.');
      }
      if (mounted) setState(() => _status = 'Connected to KALI. Speak or type a message.');
    } catch (_) {
      if (mounted) setState(() => _status = 'Voice ready. KALI chat server is unavailable.');
    }
  }

  Future<void> _sendToKali() async {
    final text = _text.text.trim();
    if (text.isEmpty || _chatBusy) return;
    await _speech.stop();
    await _tts.stop();
    setState(() {
      _listening = false;
      _speaking = false;
      _chatBusy = true;
      _status = 'Understanding your request…';
      _reply = '';
    });
    try {
      // While push-to-talk is active, the configured wake phrase gets its configured greeting.
      if (_matchesWakePhrase(text)) {
        await _deliverReply(_wakeGreeting);
        return;
      }

      if (KaliConversationCommand.isStartNew(text)) {
        await _startNewConversation();
        return;
      }

      // Explicit remember commands save only what the user asks KALI to keep.
      final memoryInput = text.trim().replaceFirst(
        RegExp('^(?:hey|hi)\\s+' + RegExp.escape(_assistantName) + '[, ]*', caseSensitive: false),
        '',
      );
      final memoryDraft = KaliMemoryService.memoryFromCommand(memoryInput);
      if (memoryDraft != null) {
        final remoteRemember = RegExp(
          r'^(?:please\s+)?remember(?:\s+that)?\s+',
          caseSensitive: false,
        ).hasMatch(memoryInput);
        final remoteReply = remoteRemember ? await _remoteMemoryReply(memoryInput) : null;
        if (remoteReply != null) {
          await _deliverReply(remoteReply);
        } else {
          await KaliMemoryService.instance.add(memoryDraft);
          await _deliverReply('I saved that to your private KALI memory on this phone. Pair KALI with its server to use memories in AI conversations.');
        }
        return;
      }
      final lowerMemoryRequest = text.toLowerCase().trim().replaceAll(RegExp(r'[?!.]+$'), '');
      if (lowerMemoryRequest == 'what do you remember' ||
          lowerMemoryRequest == 'show my memories' ||
          lowerMemoryRequest == 'what have you remembered') {
        final remoteReply = await _remoteMemoryReply(text);
        if (remoteReply != null) {
          await _deliverReply(remoteReply);
        } else {
          final memories = await KaliMemoryService.instance.list();
          final answer = memories.isEmpty
              ? 'I do not have any saved memories yet.'
              : 'Your saved memories are: ' + memories.take(8).map((item) => item.content).join('; ');
          await _deliverReply(answer);
        }
        return;
      }

      // Local reminder creation is available even when no PC is paired.
      final reminderDraft = KaliReminderCommandParser.parse(text);
      if (reminderDraft != null) {
        await KaliReminderService.instance.add(reminderDraft.title, reminderDraft.scheduledAt);
        final when = MaterialLocalizations.of(context).formatFullDate(reminderDraft.scheduledAt);
        await _deliverReply('Okay. I will remind you to ${reminderDraft.title} on $when at ${TimeOfDay.fromDateTime(reminderDraft.scheduledAt).format(context)}.');
        return;
      }
      final lowerRequest = text.toLowerCase().trim();
      final cancelMatch = RegExp(
        r'^(?:cancel|delete) (?:my )?reminder(?: to| for)? (.+)$',
        caseSensitive: false,
      ).firstMatch(text.trim());
      if (cancelMatch != null) {
        final requestedTitle = cancelMatch.group(1)!.trim().toLowerCase();
        final reminders = await KaliReminderService.instance.list();
        final matches = reminders.where((item) =>
            !item.completed && item.title.trim().toLowerCase() == requestedTitle).toList();
        if (matches.length == 1) {
          await KaliReminderService.instance.delete(matches.single.id);
          await _deliverReply('Cancelled your reminder to ${matches.single.title}.');
        } else if (matches.isEmpty) {
          await _deliverReply('I could not find an upcoming reminder with that exact title.');
        } else {
          await _deliverReply('I found more than one matching reminder. Please choose the one to cancel in the Reminders page.');
        }
        return;
      }
      if (lowerRequest == 'what are my reminders' || lowerRequest == 'my reminders' ||
          lowerRequest == 'what is my schedule' || lowerRequest == 'what is my schedule for today') {
        final reminders = await KaliReminderService.instance.list();
        final now = DateTime.now();
        final todayOnly = lowerRequest.endsWith('for today');
        final pending = reminders.where((item) {
          final when = item.scheduledAt;
          final isToday = when.year == now.year && when.month == now.month && when.day == now.day;
          return !item.completed && when.isAfter(now) && (!todayOnly || isToday);
        }).toList();
        final summary = pending.isEmpty
            ? (todayOnly ? 'You have no more reminders scheduled for today.' : 'You have no upcoming reminders.')
            : (todayOnly ? 'For today: ' : 'Your upcoming reminders are: ') +
                pending.take(5).map((item) => item.title + ', ' + TimeOfDay.fromDateTime(item.scheduledAt).format(context)).join('; ');
        await _deliverReply(summary);
        return;
      }
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final activeProfile = await _profileStore.load();
      if (activeProfile != null) {
        await KaliConversationSessionStore.save(
          serverUrl: activeProfile.serverUrl,
          deviceId: activeProfile.deviceId,
          conversationId: _conversationId,
        );
      }
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  Future<void> _openConversationHistory() async {
    final api = _api;
    if (api == null || _chatBusy) {
      if (mounted) setState(() => _status =
          'Pair KALI with its server to browse saved conversations.');
      return;
    }
    final selectedId = await Navigator.of(context).push<String>(
      MaterialPageRoute(
        builder: (_) => KaliConversationHistoryPage(
          api: api,
          activeConversationId: _conversationId,
        ),
      ),
    );
    if (!mounted || selectedId == null) return;
    if (selectedId.isEmpty) {
      _conversationId = null;
      await KaliConversationSessionStore.clear();
      if (mounted) setState(() {
        _reply = '';
        _status = 'Saved active conversation deleted. A new chat is ready.';
      });
      return;
    }
    try {
      final result = await api.conversationMessages(selectedId, limit: 500);
      result.throwIfError();
      final raw = result.body['messages'];
      final messages = raw is List ? raw.whereType<Map>().toList() : <Map>[];
      final lastAssistant = messages.reversed.firstWhere(
        (message) => message['role'] == 'assistant',
        orElse: () => <String, dynamic>{},
      );
      final profile = await _profileStore.load();
      _conversationId = selectedId;
      if (profile != null) {
        await KaliConversationSessionStore.save(
          serverUrl: profile.serverUrl,
          deviceId: profile.deviceId,
          conversationId: selectedId,
        );
      }
      if (!mounted) return;
      setState(() {
        _reply = lastAssistant['text']?.toString() ?? '';
        _status = 'Saved conversation restored. Continue whenever you are ready.';
      });
    } catch (_) {
      if (mounted) setState(() =>
          _status = 'Could not restore that saved conversation.');
    }
  }

  Future<void> _startNewConversation() async {
    _conversationId = null;
    await KaliConversationSessionStore.clear();
    if (!mounted) return;
    _text.clear();
    setState(() {
      _transcript = '';
      _reply = '';
      _status = 'New conversation ready.';
    });
    await _deliverReply(
      'Started a fresh conversation. Your previous saved conversations are not deleted.',
      status: 'New conversation ready.',
    );
  }

  Future<String?> _remoteMemoryReply(String text) async {
    final api = _api;
    final agentId = _agentId;
    if (api == null || agentId == null) return null;
    var remoteText = text.trim().replaceFirst(
      RegExp('^(?:hey|hi)\\s+' + RegExp.escape(_assistantName) + '[, ]*', caseSensitive: false),
      '',
    );
    final normalized = remoteText.toLowerCase().replaceAll(RegExp(r'[?!.]'), '').trim();
    if (normalized == 'what do you remember' ||
        normalized == 'show my memories' ||
        normalized == 'what have you remembered') {
      remoteText = 'what do you remember about me';
    }
    final response = await api.chat(
      agentId: agentId,
      text: remoteText,
      conversationId: _conversationId,
    );
    _conversationId = response['conversation_id']?.toString();
    final activeProfile = await _profileStore.load();
    if (activeProfile != null) {
      await KaliConversationSessionStore.save(
        serverUrl: activeProfile.serverUrl,
        deviceId: activeProfile.deviceId,
        conversationId: _conversationId,
      );
    }
    final plan = response['plan'] as Map<String, dynamic>;
    final reply = plan['reply']?.toString().trim();
    return reply == null || reply.isEmpty ? 'KALI did not return a memory response.' : reply;
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: _chatBusy ? null : _startNewConversation,
              icon: const Icon(Icons.add_comment_rounded),
              label: const Text('New conversation'),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: _chatBusy || _api == null ? null : _openConversationHistory,
              icon: const Icon(Icons.history_rounded),
              label: const Text('Conversation history'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
,
        caseSensitive: false,
      ).firstMatch(text.trim());
      if (cancelMatch != null) {
        final requestedTitle = cancelMatch.group(1)!.trim().toLowerCase();
        final reminders = await KaliReminderService.instance.list();
        final matches = reminders.where((item) =>
            !item.completed && item.title.toLowerCase() == requestedTitle).toList();
        if (matches.length == 1) {
          await KaliReminderService.instance.delete(matches.single.id);
          await _deliverReply('Cancelled your reminder: ${matches.single.title}.');
        } else if (matches.isEmpty) {
          await _deliverReply('I could not find an active reminder with that exact title.');
        } else {
          await _deliverReply('I found more than one matching reminder. Open Reminders to choose the one to delete.');
        }
        return;
      }
      final lowerRequest = text.trim().toLowerCase();
      if (lowerRequest == 'what are my reminders' || lowerRequest == 'my reminders' ||
          lowerRequest == 'what is my schedule' || lowerRequest == 'what is my schedule for today') {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => item.title + ', ' + TimeOfDay.fromDateTime(item.scheduledAt).format(context)).join('; ');
        await _deliverReply(summary);
        return;
      }
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
), '');
      if (lowerMemoryRequest == 'what do you remember' ||
          lowerMemoryRequest == 'show my memories' ||
          lowerMemoryRequest == 'what have you remembered') {
        final memories = await KaliMemoryService.instance.list();
        final answer = memories.isEmpty
            ? 'I do not have any saved memories yet.'
            : 'Your saved memories are: ' +
                memories.take(8).map((item) => item.content).join('; ');
        await _deliverReply(answer);
        return;
      }

      // Local reminder creation is available even when no PC is paired.
      final reminderDraft = KaliReminderCommandParser.parse(text);
      if (reminderDraft != null) {
        await KaliReminderService.instance.add(reminderDraft.title, reminderDraft.scheduledAt);
        final when = MaterialLocalizations.of(context).formatFullDate(reminderDraft.scheduledAt);
        await _deliverReply('Okay. I will remind you to ${reminderDraft.title} on $when at ${TimeOfDay.fromDateTime(reminderDraft.scheduledAt).format(context)}.');
        return;
      }
      final lowerRequest = text.toLowerCase().trim();
      final cancelMatch = RegExp(
        r'^(?:cancel|delete) (?:my )?reminder(?: to| for)? (.+)$',
        caseSensitive: false,
      ).firstMatch(text.trim());
      if (cancelMatch != null) {
        final requestedTitle = cancelMatch.group(1)!.trim().toLowerCase();
        final reminders = await KaliReminderService.instance.list();
        final matches = reminders.where((item) =>
            !item.completed && item.title.trim().toLowerCase() == requestedTitle).toList();
        if (matches.length == 1) {
          await KaliReminderService.instance.delete(matches.single.id);
          await _deliverReply('Cancelled your reminder to ${matches.single.title}.');
        } else if (matches.isEmpty) {
          await _deliverReply('I could not find an upcoming reminder with that exact title.');
        } else {
          await _deliverReply('I found more than one matching reminder. Please choose the one to cancel in the Reminders page.');
        }
        return;
      }
      if (lowerRequest == 'what are my reminders' || lowerRequest == 'my reminders' ||
          lowerRequest == 'what is my schedule' || lowerRequest == 'what is my schedule for today') {
        final reminders = await KaliReminderService.instance.list();
        final now = DateTime.now();
        final todayOnly = lowerRequest.endsWith('for today');
        final pending = reminders.where((item) {
          final when = item.scheduledAt;
          final isToday = when.year == now.year && when.month == now.month && when.day == now.day;
          return !item.completed && when.isAfter(now) && (!todayOnly || isToday);
        }).toList();
        final summary = pending.isEmpty
            ? (todayOnly ? 'You have no more reminders scheduled for today.' : 'You have no upcoming reminders.')
            : (todayOnly ? 'For today: ' : 'Your upcoming reminders are: ') +
                pending.take(5).map((item) => item.title + ', ' + TimeOfDay.fromDateTime(item.scheduledAt).format(context)).join('; ');
        await _deliverReply(summary);
        return;
      }
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
,
        caseSensitive: false,
      ).firstMatch(text.trim());
      if (cancelMatch != null) {
        final requestedTitle = cancelMatch.group(1)!.trim().toLowerCase();
        final reminders = await KaliReminderService.instance.list();
        final matches = reminders.where((item) =>
            !item.completed && item.title.toLowerCase() == requestedTitle).toList();
        if (matches.length == 1) {
          await KaliReminderService.instance.delete(matches.single.id);
          await _deliverReply('Cancelled your reminder: ${matches.single.title}.');
        } else if (matches.isEmpty) {
          await _deliverReply('I could not find an active reminder with that exact title.');
        } else {
          await _deliverReply('I found more than one matching reminder. Open Reminders to choose the one to delete.');
        }
        return;
      }
      final lowerRequest = text.trim().toLowerCase();
      if (lowerRequest == 'what are my reminders' || lowerRequest == 'my reminders' ||
          lowerRequest == 'what is my schedule' || lowerRequest == 'what is my schedule for today') {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => item.title + ', ' + TimeOfDay.fromDateTime(item.scheduledAt).format(context)).join('; ');
        await _deliverReply(summary);
        return;
      }
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false)
        .hasMatch(remoteText)) {
      remoteText = 'what do you remember about me';
    }
    final response = await api.chat(
      agentId: agentId,
      text: remoteText,
      conversationId: _conversationId,
    );
    _conversationId = response['conversation_id']?.toString();
    final plan = response['plan'] as Map<String, dynamic>;
    final reply = plan['reply']?.toString().trim();
    return reply == null || reply.isEmpty ? 'KALI did not return a memory response.' : reply;
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
,
        caseSensitive: false,
      ).firstMatch(text.trim());
      if (cancelMatch != null) {
        final requestedTitle = cancelMatch.group(1)!.trim().toLowerCase();
        final reminders = await KaliReminderService.instance.list();
        final matches = reminders.where((item) =>
            !item.completed && item.title.toLowerCase() == requestedTitle).toList();
        if (matches.length == 1) {
          await KaliReminderService.instance.delete(matches.single.id);
          await _deliverReply('Cancelled your reminder: ${matches.single.title}.');
        } else if (matches.isEmpty) {
          await _deliverReply('I could not find an active reminder with that exact title.');
        } else {
          await _deliverReply('I found more than one matching reminder. Open Reminders to choose the one to delete.');
        }
        return;
      }
      final lowerRequest = text.trim().toLowerCase();
      if (lowerRequest == 'what are my reminders' || lowerRequest == 'my reminders' ||
          lowerRequest == 'what is my schedule' || lowerRequest == 'what is my schedule for today') {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => item.title + ', ' + TimeOfDay.fromDateTime(item.scheduledAt).format(context)).join('; ');
        await _deliverReply(summary);
        return;
      }
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
), '');
      if (lowerMemoryRequest == 'what do you remember' ||
          lowerMemoryRequest == 'show my memories' ||
          lowerMemoryRequest == 'what have you remembered') {
        final memories = await KaliMemoryService.instance.list();
        final answer = memories.isEmpty
            ? 'I do not have any saved memories yet.'
            : 'Your saved memories are: ' +
                memories.take(8).map((item) => item.content).join('; ');
        await _deliverReply(answer);
        return;
      }

      // Local reminder creation is available even when no PC is paired.
      final reminderDraft = KaliReminderCommandParser.parse(text);
      if (reminderDraft != null) {
        await KaliReminderService.instance.add(reminderDraft.title, reminderDraft.scheduledAt);
        final when = MaterialLocalizations.of(context).formatFullDate(reminderDraft.scheduledAt);
        await _deliverReply('Okay. I will remind you to ${reminderDraft.title} on $when at ${TimeOfDay.fromDateTime(reminderDraft.scheduledAt).format(context)}.');
        return;
      }
      final lowerRequest = text.toLowerCase().trim();
      final cancelMatch = RegExp(
        r'^(?:cancel|delete) (?:my )?reminder(?: to| for)? (.+)$',
        caseSensitive: false,
      ).firstMatch(text.trim());
      if (cancelMatch != null) {
        final requestedTitle = cancelMatch.group(1)!.trim().toLowerCase();
        final reminders = await KaliReminderService.instance.list();
        final matches = reminders.where((item) =>
            !item.completed && item.title.trim().toLowerCase() == requestedTitle).toList();
        if (matches.length == 1) {
          await KaliReminderService.instance.delete(matches.single.id);
          await _deliverReply('Cancelled your reminder to ${matches.single.title}.');
        } else if (matches.isEmpty) {
          await _deliverReply('I could not find an upcoming reminder with that exact title.');
        } else {
          await _deliverReply('I found more than one matching reminder. Please choose the one to cancel in the Reminders page.');
        }
        return;
      }
      if (lowerRequest == 'what are my reminders' || lowerRequest == 'my reminders' ||
          lowerRequest == 'what is my schedule' || lowerRequest == 'what is my schedule for today') {
        final reminders = await KaliReminderService.instance.list();
        final now = DateTime.now();
        final todayOnly = lowerRequest.endsWith('for today');
        final pending = reminders.where((item) {
          final when = item.scheduledAt;
          final isToday = when.year == now.year && when.month == now.month && when.day == now.day;
          return !item.completed && when.isAfter(now) && (!todayOnly || isToday);
        }).toList();
        final summary = pending.isEmpty
            ? (todayOnly ? 'You have no more reminders scheduled for today.' : 'You have no upcoming reminders.')
            : (todayOnly ? 'For today: ' : 'Your upcoming reminders are: ') +
                pending.take(5).map((item) => item.title + ', ' + TimeOfDay.fromDateTime(item.scheduledAt).format(context)).join('; ');
        await _deliverReply(summary);
        return;
      }
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
,
        caseSensitive: false,
      ).firstMatch(text.trim());
      if (cancelMatch != null) {
        final requestedTitle = cancelMatch.group(1)!.trim().toLowerCase();
        final reminders = await KaliReminderService.instance.list();
        final matches = reminders.where((item) =>
            !item.completed && item.title.toLowerCase() == requestedTitle).toList();
        if (matches.length == 1) {
          await KaliReminderService.instance.delete(matches.single.id);
          await _deliverReply('Cancelled your reminder: ${matches.single.title}.');
        } else if (matches.isEmpty) {
          await _deliverReply('I could not find an active reminder with that exact title.');
        } else {
          await _deliverReply('I found more than one matching reminder. Open Reminders to choose the one to delete.');
        }
        return;
      }
      final lowerRequest = text.trim().toLowerCase();
      if (lowerRequest == 'what are my reminders' || lowerRequest == 'my reminders' ||
          lowerRequest == 'what is my schedule' || lowerRequest == 'what is my schedule for today') {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => item.title + ', ' + TimeOfDay.fromDateTime(item.scheduledAt).format(context)).join('; ');
        await _deliverReply(summary);
        return;
      }
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
, caseSensitive: false).hasMatch(text.trim())) {
        final reminders = await KaliReminderService.instance.list();
        final pending = reminders.where((item) => !item.completed && item.scheduledAt.isAfter(DateTime.now())).toList();
        final summary = pending.isEmpty
            ? 'You have no upcoming reminders.'
            : 'Your upcoming reminders are: ' + pending.take(5).map((item) => '${item.title}, ${TimeOfDay.fromDateTime(item.scheduledAt).format(context)}').join('; ');
        await _deliverReply(summary);
        return;
      }

      // Phone-native actions do not require a paired PC.
      final phoneReply = await _phoneActions.execute(text);
      if (phoneReply != null) {
        await _deliverReply(phoneReply);
        return;
      }

      final api = _api;
      final agentId = _agentId;
      if (api == null || agentId == null) {
        await _deliverReply(
          'I can open supported apps and search Google or ChatGPT from this phone. '
          'For open-ended AI conversation and advice, connect KALI to its AI server first.',
        );
        return;
      }

      setState(() => _status = '$_assistantName is thinking…');
      final response = await api.chat(
        agentId: agentId,
        text: text,
        conversationId: _conversationId,
      );
      final plan = response['plan'] as Map<String, dynamic>;
      final answer = plan['reply']?.toString().trim() ?? '';
      final notice = plan['notice']?.toString();
      final proposals = plan['proposals'];
      _conversationId = response['conversation_id']?.toString();
      final output = answer.isEmpty ? 'I could not form a response.' : answer;
      await _deliverReply(output, status: notice == null || notice.isEmpty
          ? '$_assistantName replied.'
          : '$_assistantName replied. $notice');
      if (proposals is List && proposals.isNotEmpty && mounted) {
        setState(() => _status = '$_assistantName prepared ${proposals.length} action proposal(s). No action was run.');
      }
    } catch (error) {
      if (mounted) setState(() => _status = error is KaliApiException
          ? '${error.code}: ${error.message}'
          : 'Could not complete that request. Check the app or server connection.');
    } finally {
      if (mounted) setState(() {
        _chatBusy = false;
        _speaking = false;
      });
    }
  }

  bool _matchesWakePhrase(String text) =>
      text.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim() ==
      _wakePhrase.toLowerCase().replaceAll(RegExp(r'[^a-z0-9 ]'), '').trim();

  Future<void> _deliverReply(String output, {String? status}) async {
    if (!mounted) return;
    setState(() {
      _reply = output;
      _status = status ?? '$_assistantName: $output';
      _speaking = true;
    });
    try {
      await _tts.speak(output);
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  String _voiceId(Map voice) => '${voice['name'] ?? 'System voice'}|${voice['locale'] ?? ''}';

  Future<void> _startListening() async {
    if (!_available || _speaking) return;
    await _tts.stop();
    setState(() {
      _transcript = '';
      _autoSubmittedSpeech = false;
      _status = 'Listening…';
      _listening = true;
    });
    await _speech.listen(
      onResult: (result) {
        if (!mounted) return;
        setState(() {
          _transcript = result.recognizedWords;
          _text.value = TextEditingValue(
            text: result.recognizedWords,
            selection: TextSelection.collapsed(offset: result.recognizedWords.length),
          );
          if (result.finalResult) _status = 'Speech captured. Sending to KALI…';
        });
        if (result.finalResult && !_autoSubmittedSpeech && result.recognizedWords.trim().isNotEmpty) {
          _autoSubmittedSpeech = true;
          unawaited(_sendToKali());
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        partialResults: true,
      ),
    );
  }

  Future<void> _stopListening() async {
    await _speech.stop();
    if (mounted) setState(() {
      _listening = false;
      _status = _transcript.isEmpty ? 'No speech was captured.' : 'Speech captured. You can edit it below.';
    });
  }

  Future<void> _speakTest() async {
    final words = _text.text.trim().isEmpty ? _transcript.trim() : _text.text.trim();
    if (words.isEmpty) {
      setState(() => _status = 'Speak or type something first.');
      return;
    }
    await _speech.stop();
    setState(() {
      _listening = false;
      _speaking = true;
      _status = 'KALI is speaking…';
    });
    try {
      await _tts.speak(words);
    } catch (error) {
      if (mounted) setState(() => _status = 'Speech output failed: $error');
    } finally {
      if (mounted) setState(() {
        _speaking = false;
        _status = 'Voice output finished.';
      });
    }
  }

  Future<void> _stopSpeaking() async {
    await _tts.stop();
    if (mounted) setState(() {
      _speaking = false;
      _status = 'Speech stopped.';
    });
  }

  @override
  void dispose() {
    _speech.cancel();
    _tts.stop();
    _api?.close();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _voiceBg,
      appBar: AppBar(title: Text('$_assistantName VOICE'), backgroundColor: _voiceBg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: _voiceSurface,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(color: _voiceGold.withValues(alpha: 0.25)),
              ),
              child: Column(
                children: [
                  Icon(
                    _listening ? Icons.graphic_eq_rounded : _speaking ? Icons.volume_up_rounded : Icons.mic_none_rounded,
                    color: _voiceGold, size: 54,
                  ),
                  const SizedBox(height: 14),
                  Text(_status, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white70, height: 1.4)),
                  const SizedBox(height: 20),
                  SizedBox(
                    width: 82, height: 82,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        shape: const CircleBorder(),
                        backgroundColor: _voiceGold,
                        foregroundColor: Colors.black,
                      ),
                      onPressed: !_available ? null : _listening ? _stopListening : _startListening,
                      child: Icon(_listening ? Icons.stop_rounded : Icons.mic_rounded, size: 34),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(_listening ? 'Tap to stop listening' : 'Speak naturally; KALI sends when you pause',
                    style: const TextStyle(color: Colors.white54, fontSize: 12)),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text('What KALI heard', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(
                hintText: _transcript.isEmpty ? 'Your recognized words will appear here…' : _transcript,
                filled: true, fillColor: _voiceSurface,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _chatBusy ? null : _sendToKali,
              icon: _chatBusy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_rounded),
              label: Text(_chatBusy ? 'Thinking…' : 'Send to KALI'),
            ),
            if (_reply.isNotEmpty) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: _voiceSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: _voiceGold.withValues(alpha: 0.22)),
                ),
                child: Text(_reply, style: const TextStyle(height: 1.5)),
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _speaking ? _stopSpeaking : _speakTest,
              icon: Icon(_speaking ? Icons.stop_rounded : Icons.volume_up_rounded),
              label: Text(_speaking ? 'Stop speaking' : 'Test KALI voice'),
            ),
            const SizedBox(height: 16),
            if (_voices.isNotEmpty) ...[
              const Text('English voice', style: TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _selectedVoice,
                isExpanded: true,
                decoration: InputDecoration(
                  filled: true, fillColor: _voiceSurface,
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                ),
                hint: const Text('Use device default voice'),
                items: _voices.map((voice) {
                  final name = voice['name']?.toString() ?? 'System voice';
                  final locale = voice['locale']?.toString() ?? '';
                  return DropdownMenuItem(
                    value: _voiceId(voice),
                    child: Text('$name · $locale', overflow: TextOverflow.ellipsis),
                  );
                }).toList(),
                onChanged: (voiceId) async {
                  if (voiceId == null) return;
                  final voice = _voices.firstWhere((v) => _voiceId(v) == voiceId);
                  await _tts.setVoice(Map<String, String>.from(voice.map(
                    (key, value) => MapEntry(key.toString(), value.toString()),
                  )));
                  if (mounted) setState(() => _selectedVoice = voiceId);
                },
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              'Push-to-talk is available. Supported phone actions run locally; open-ended AI chat still needs the paired KALI AI service. Background wake-word listening is not active yet.',
              style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }
}
