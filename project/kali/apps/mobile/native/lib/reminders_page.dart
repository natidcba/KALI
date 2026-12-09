import 'package:flutter/material.dart';
import 'reminder_service.dart';
const _gold = Color(0xFFD6AE55); const _surface = Color(0xFF15171C);
class KaliRemindersPage extends StatefulWidget { const KaliRemindersPage({super.key}); @override State<KaliRemindersPage> createState() => _KaliRemindersPageState(); }
class _KaliRemindersPageState extends State<KaliRemindersPage> {
  final _service = KaliReminderService.instance; late Future<List<KaliReminder>> _items;
  @override void initState() { super.initState(); _items = _load(); }
  Future<List<KaliReminder>> _load() async { await _service.initialize(); return _service.list(); }
  void _refresh() => setState(() => _items = _load());
  Future<void> _create() async {
    final title = TextEditingController(); var when = DateTime.now().add(const Duration(hours: 1));
    final ok = await showDialog<bool>(context: context, builder: (dc) => StatefulBuilder(builder: (context, update) => AlertDialog(
      backgroundColor: _surface, title: const Text('New reminder'),
      content: Column(mainAxisSize: MainAxisSize.min, children: [
        TextField(controller: title, autofocus: true, decoration: const InputDecoration(labelText: 'What should KALI remind you about?')),
        const SizedBox(height: 14),
        OutlinedButton.icon(icon: const Icon(Icons.calendar_today_rounded), label: Text(when.day.toString()+'/'+when.month.toString()+'/'+when.year.toString()), onPressed: () async {
          final d = await showDatePicker(context: context, initialDate: when, firstDate: DateTime.now(), lastDate: DateTime.now().add(const Duration(days: 1095)));
          if (d != null) update(() => when = DateTime(d.year,d.month,d.day,when.hour,when.minute));
        }),
        OutlinedButton.icon(icon: const Icon(Icons.schedule_rounded), label: Text(TimeOfDay.fromDateTime(when).format(context)), onPressed: () async {
          final t = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(when));
          if (t != null) update(() => when = DateTime(when.year,when.month,when.day,t.hour,t.minute));
        }),
      ]),
      actions: [TextButton(onPressed: () => Navigator.pop(dc,false), child: const Text('Cancel')), FilledButton(onPressed: () => Navigator.pop(dc,true), child: const Text('Save'))],
    )));
    if (ok != true) { title.dispose(); return; }
    try { await _service.add(title.text,when); if (mounted) { ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Reminder saved.'))); _refresh(); } }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString()))); }
    finally { title.dispose(); }
  }
  @override Widget build(BuildContext context) => Scaffold(
    backgroundColor: const Color(0xFF090A0D), appBar: AppBar(title: const Text('Reminders'), actions: [IconButton(onPressed: _create, icon: const Icon(Icons.add_rounded))]),
    floatingActionButton: FloatingActionButton(onPressed: _create, backgroundColor: _gold, foregroundColor: Colors.black, child: const Icon(Icons.add)),
    body: FutureBuilder<List<KaliReminder>>(future: _items, builder: (context,s) {
      if (s.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
      final items = s.data ?? const <KaliReminder>[];
      if (items.isEmpty) return Center(child: Padding(padding: const EdgeInsets.all(28), child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Icon(Icons.notifications_none_rounded,color:_gold,size:48), const SizedBox(height:14),
        const Text('Nothing scheduled yet',style:TextStyle(fontSize:19,fontWeight:FontWeight.w700)), const SizedBox(height:8),
        const Text('Create a reminder here or ask KALI by voice.',textAlign:TextAlign.center,style:TextStyle(color:Colors.white54)),
        const SizedBox(height:18), FilledButton.icon(onPressed:_create,icon:const Icon(Icons.add),label:const Text('Create reminder')),
      ])));
      return ListView.separated(padding:const EdgeInsets.fromLTRB(18,18,18,90),itemCount:items.length,separatorBuilder:(_,__)=>const SizedBox(height:10),itemBuilder:(context,i) {
        final item=items[i]; final date=MaterialLocalizations.of(context).formatMediumDate(item.scheduledAt); final clock=TimeOfDay.fromDateTime(item.scheduledAt).format(context);
        return Card(color:_surface,child:ListTile(
          leading:Icon(item.completed?Icons.check_circle_rounded:Icons.notifications_active_outlined,color:item.completed?Colors.greenAccent:_gold),
          title:Text(item.title,style:TextStyle(fontWeight:FontWeight.w600,decoration:item.completed?TextDecoration.lineThrough:null,color:item.completed?Colors.white54:Colors.white)),
          subtitle:Text(date+' · '+clock+(item.completed?' · Completed':''),style:const TextStyle(color:Colors.white54)),
          trailing:PopupMenuButton<String>(onSelected:(v) async { if(v=='done') await _service.complete(item.id); if(v=='delete') await _service.delete(item.id); _refresh(); },
            itemBuilder:(_)=>[if(!item.completed) const PopupMenuItem(value:'done',child:Text('Mark complete')),const PopupMenuItem(value:'delete',child:Text('Delete'))]),
        ));
      });
    }),
  );
}