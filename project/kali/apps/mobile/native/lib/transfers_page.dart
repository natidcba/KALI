// ignore_for_file: deprecated_member_use
import 'dart:convert';
import 'dart:io';
import 'package:crypto/crypto.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'protocol/api_client.dart';
import 'protocol/ed25519_signer.dart';
import 'protocol/phone_profile_store.dart';

const _gold = Color(0xFFD6AE55);
const _surface = Color(0xFF15171C);
const _chunk = 96 * 1024;
const _maxBytes = 25 * 1024 * 1024;
const _allowed = <String>{'pdf','txt','md','csv','rtf','docx','xlsx','pptx','odt','ods','odp','png','jpg','jpeg','gif','webp','bmp','tif','tiff','heic','mp3','wav','flac','m4a','ogg','aac','mp4','mkv','avi','mov','webm','wmv','zip','json','xml','yaml','yml','log'};

class KaliTransfersPage extends StatefulWidget {
  const KaliTransfersPage({super.key, required this.device});
  final Map<String, dynamic> device;
  @override
  State<KaliTransfersPage> createState() => _KaliTransfersPageState();
}

class _KaliTransfersPageState extends State<KaliTransfersPage> {
  final _profiles = KaliPhoneProfileStore();
  final _keys = KaliDeviceKeyStore();
  KaliApiClient? _api;
  String? _phoneId;
  List<Map<String,dynamic>> _roots = [];
  int? _rootId;
  bool _loading = true, _busy = false;
  double _progress = 0;
  String _progressText = '';
  String? _error, _success;

  List<String> get _scopes => widget.device['scopes'] is List ? (widget.device['scopes'] as List).map((v)=>v.toString()).toList() : const [];
  bool get _online => widget.device['online']==true && widget.device['session_active']==true;
  bool get _transferAllowed => _online && _scopes.contains('files.transfer');

  @override
  void initState(){super.initState(); _init();}
  @override
  void dispose(){_api?.close(); super.dispose();}

  Future<void> _init() async {
    try {
      final p=await _profiles.load();
      if(p==null) throw StateError('Phone pairing profile is missing. Pair this phone again.');
      final signer=await _keys.load();
      if(signer==null) throw StateError('Phone identity key is missing. Pair this phone again.');
      _phoneId=p.deviceId;
      _api=KaliApiClient(baseUrl:p.serverUrl,signer:signer,deviceId:p.deviceId);
      if(mounted) setState(()=>_loading=false);
      if(_online && _scopes.contains('files.read')) await _loadRoots();
    } catch(e){if(mounted)setState(() { _loading=false; _error=e.toString(); });}
  }

  Future<Map<String,dynamic>> _call(String tool, Map<String,dynamic> args) async {
    final api=_api, phone=_phoneId, agent=widget.device['id']?.toString(), key=widget.device['public_key']?.toString();
    if(api==null||phone==null||agent==null||key==null) throw StateError('Trusted PC identity information is incomplete.');
    return api.runTool(agentId:agent,phoneId:phone,agentPublicKey:key,tool:tool,args:args);
  }

  Future<void> _loadRoots() async {
    try {
      final r=await _call('files.list_roots',{});
      final raw=r['data'] is Map ? r['data']['roots'] : null;
      if(raw is! List) throw const FormatException('Invalid approved-folder list from PC.');
      final roots=raw.whereType<Map>().map((v)=>Map<String,dynamic>.from(v)).where((v)=>v['enabled']==true).toList();
      if(mounted)setState(() { _roots=roots; _rootId=_rootId??(roots.isEmpty?null:roots.first['root_id'] as int); });
    }catch(e){if(mounted)setState(()=>_error=e.toString());}
  }

  Future<Map<String,dynamic>> _approveUpload(Map<String,dynamic> result,String name,int size,String destination) async {
    if(result['status']!='confirmation_required') return result;
    final data=result['data'];
    final conf=data is Map?data['confirmation_id']?.toString():null;
    final cid=result['command_id']?.toString();
    if(conf==null||cid==null) throw const FormatException('PC did not return a valid upload confirmation.');
    final accepted=await showDialog<bool>(context:context,barrierDismissible:false,builder:(ctx)=>AlertDialog(
      backgroundColor:_surface,
      title:const Text('Confirm sending this file?'),
      content:Column(mainAxisSize:MainAxisSize.min,crossAxisAlignment:CrossAxisAlignment.start,children:[
        const Icon(Icons.shield_outlined,color:_gold,size:30),const SizedBox(height:10),
        Text(name,style:const TextStyle(fontWeight:FontWeight.w700)),
        Text(_bytes(size),style:const TextStyle(color:Colors.white60)),
        const SizedBox(height:10),const Text('Destination on your PC',style:TextStyle(color:Colors.white54,fontSize:12)),
        SelectableText(destination,style:const TextStyle(fontSize:12)),
        const SizedBox(height:10),
        const Text('The PC verifies the full checksum before saving. Existing files are never overwritten.',style:TextStyle(color:Colors.white60,fontSize:12,height:1.4)),
      ]),
      actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Cancel')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Approve upload'))],
    ));
    if(accepted!=true||!mounted) throw const _Cancelled();
    return _api!.confirmTool(agentId:widget.device['id'].toString(),phoneId:_phoneId!,agentPublicKey:widget.device['public_key'].toString(),commandId:cid,confirmationId:conf);
  }

  Future<void> _upload() async {
    if(_busy||!_transferAllowed)return;
    setState(() { _busy=true; _error=null; _success=null; _progress=0; });
    String? uploadId;
    try {
      if(_roots.isEmpty) await _loadRoots();
      if(_roots.isEmpty||!mounted) throw StateError('No enabled PC-approved folders found. Add one on the PC first.');
      final picked=await FilePicker.platform.pickFiles(type:FileType.any,allowMultiple:false,withData:false);
      if(picked==null||picked.files.isEmpty) throw const _Cancelled();
      final item=picked.files.single;
      if(item.path==null) throw StateError('The selected file is not accessible to KALI.');
      final file=File(item.path!); final stat=await file.stat();
      final ext=item.name.contains('.')?item.name.split('.').last.toLowerCase():'';
      if(!_allowed.contains(ext)) throw StateError('This file type is blocked. Programs, scripts, shortcuts and macro-enabled files are not accepted.');
      if(stat.size<1||stat.size>_maxBytes) throw StateError('Choose a file between 1 byte and 25 MB.');
      final rootId=_rootId??(_roots.first['root_id'] as int);
      final root=_roots.firstWhere((v)=>v['root_id']==rootId);
      final hash=await sha256.bind(file.openRead()).first;
      if(mounted)setState(()=>_progressText='Waiting for PC approval');
      final begin=await _call('files.upload_begin',{'root_id':rootId,'name':item.name,'size':stat.size,'sha256':hash.toString()});
      final approved=await _approveUpload(begin,item.name,stat.size,'${root['path']} / KALI Inbox');
      if(approved['status']!='ok'||approved['data'] is! Map||approved['data']['upload_id'] is! String) throw StateError('PC did not approve or create the upload session.');
      final data=approved['data'] as Map;
      uploadId=data['upload_id'].toString();
      final chunkSize=data['chunk_size'] is int?data['chunk_size'] as int:_chunk;
      final total=data['chunks'] is int?data['chunks'] as int:(stat.size/chunkSize).ceil();
      final handle=await file.open();
      try {
        for(var i=0;i<total;i++){
          final bytes=await handle.read(chunkSize);
          if(bytes.isEmpty) throw const FormatException('The source file changed during upload.');
          await _call('files.upload_chunk',{'upload_id':uploadId,'index':i,'data':base64Encode(bytes)});
          if(mounted&&(i%3==0||i==total-1))setState(() { _progress=.05+.90*(i+1)/total; _progressText='Sending · ${i+1} of $total chunks'; });
        }
      } finally {await handle.close();}
      if(mounted)setState(() { _progress=.97; _progressText='Verifying on PC'; });
      final done=await _call('files.upload_finish',{'upload_id':uploadId});
      if(done['status']!='ok'||done['data'] is! Map) throw StateError('PC could not verify and save the file.');
      final saved=done['data'] as Map; uploadId=null;
      if(mounted)setState(() { _progress=1; _progressText='Upload complete'; _success='Saved as ${saved['saved_as']} in KALI Inbox on ${widget.device['name']??'your PC'}.'; });
    } on _Cancelled {
      if(uploadId!=null){try{await _call('files.upload_cancel',{'upload_id':uploadId});}catch(_){}}
      if(mounted)setState(() { _progress=0; _progressText=''; });
    } catch(e) {
      if(uploadId!=null){try{await _call('files.upload_cancel',{'upload_id':uploadId});}catch(_){}}
      if(mounted)setState(()=>_error=e.toString());
    } finally {if(mounted)setState(()=>_busy=false);}
  }

  Future<void> _download(Map<String,dynamic> file) async {
    if(_busy||!_transferAllowed)return;
    final id=file['file_id']; if(id is! int)return;
    setState(() { _busy=true; _error=null; _success=null; _progress=0; _progressText='Preparing download'; });
    File? partial; IOSink? sink;
    try {
      final result=await _call('files.download_info',{'file_id':id});
      final info=result['data'];
      if(result['status']!='ok'||info is! Map) throw StateError('PC could not prepare this download.');
      final size=info['size'] as int, chunks=info['chunks'] as int, version=info['version'].toString(), expected=info['sha256'].toString();
      if(size>_maxBytes||chunks<1||chunks>1000)throw StateError('File exceeds KALI transfer limits.');
      final docs=await getApplicationDocumentsDirectory();
      final dir=Directory('${docs.path}/KALI Downloads'); await dir.create(recursive:true);
      final name=_safeName(info['name']?.toString()??'KALI-download');
      final stamp=DateTime.now().millisecondsSinceEpoch;
      partial=File('${dir.path}/.$stamp.part'); sink=partial.openWrite();
      for(var i=0;i<chunks;i++){
        final part=await _call('files.download_chunk',{'file_id':id,'version':version,'index':i});
        final data=part['data'];
        if(part['status']!='ok'||data is! Map||data['index']!=i||data['data'] is! String)throw const FormatException('Invalid file chunk; download stopped.');
        final bytes=base64Decode(data['data'] as String);
        if(bytes.length>_chunk)throw const FormatException('File chunk exceeded the allowed size.');
        sink.add(bytes);
        if(mounted&&(i%3==0||i==chunks-1))setState(() { _progress=(i+1)/chunks; _progressText='Downloading · ${i+1} of $chunks chunks'; });
      }
      await sink.flush();await sink.close();sink=null;
      if(await partial.length()!=size||(await sha256.bind(partial.openRead()).first).toString()!=expected)throw const FormatException('Checksum verification failed. The incomplete file was discarded.');
      var dest=File('${dir.path}/$name');
      if(await dest.exists()){
        final dot=name.lastIndexOf('.');final stem=dot>0?name.substring(0,dot):name;final ext=dot>0?name.substring(dot):'';
        dest=File('${dir.path}/$stem ($stamp)$ext');
      }
      await partial.rename(dest.path);partial=null;
      if(mounted)setState(() { _progress=1; _progressText='Download verified'; _success='Saved on this phone: ${dest.path}'; });
    }catch(e){if(mounted)setState(()=>_error=e.toString());}
    finally{await sink?.close();if(partial!=null&&await partial.exists())await partial.delete();if(mounted)setState(()=>_busy=false);}
  }

  static String _safeName(String s){final v=s.replaceAll(RegExp(r'[/\\<>:"|?*\x00-\x1F]'),'_').trim();return v.isEmpty||v=='.'||v=='..'?'KALI-download':v;}
  static String _bytes(int n)=>n<1024?'$n B':n<1048576?'${(n/1024).toStringAsFixed(1)} KB':'${(n/1048576).toStringAsFixed(1)} MB';

  @override
  Widget build(BuildContext context){
    if(_loading)return const Scaffold(body:Center(child:CircularProgressIndicator(color:_gold)));
    return Scaffold(
      appBar:AppBar(title:const Text('File transfers'),backgroundColor:const Color(0xFF0D0F12)),
      body:SafeArea(child:ListView(physics:const BouncingScrollPhysics(),padding:const EdgeInsets.fromLTRB(18,12,18,28),children:[
        AnimatedContainer(duration:const Duration(milliseconds:300),curve:Curves.easeOutCubic,padding:const EdgeInsets.all(18),decoration:BoxDecoration(color:_surface,borderRadius:BorderRadius.circular(22),border:Border.all(color:_gold.withValues(alpha:.2))),
          child:Row(children:[const Icon(Icons.sync_alt_rounded,color:_gold,size:30),const SizedBox(width:12),Expanded(child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[Text(widget.device['name']?.toString()??'Your PC',style:const TextStyle(fontWeight:FontWeight.w700)),const SizedBox(height:4),Text(_online?'Secure session active':'PC must be online and connected',style:const TextStyle(color:Colors.white54,fontSize:12))])),Icon(_online?Icons.verified_user_rounded:Icons.cloud_off_rounded,color:_online?Colors.greenAccent:Colors.orangeAccent)])),
        const SizedBox(height:22),
        const Text('Send to PC',style:TextStyle(fontSize:20,fontWeight:FontWeight.w700)),
        const SizedBox(height:6),
        const Text('Choose an approved PC folder. Every upload is approved on your phone and saved to KALI Inbox.',style:TextStyle(color:Colors.white54,fontSize:12,height:1.45)),
        const SizedBox(height:12),
        if(!_scopes.contains('files.transfer')||!_scopes.contains('files.read'))_notice('Read and transfer permissions required','Ask the PC owner to grant both files.read (to choose an approved destination) and files.transfer.')
        else ...[
          if(_roots.isEmpty)OutlinedButton.icon(onPressed:_busy?null:_loadRoots,icon:const Icon(Icons.refresh_rounded),label:const Text('Load approved destinations'))
          else DropdownButtonFormField<int>(value:_rootId,dropdownColor:_surface,decoration:const InputDecoration(labelText:'Approved destination folder',border:OutlineInputBorder()),items:_roots.map((r)=>DropdownMenuItem<int>(value:r['root_id'] as int,child:Text(r['path'].toString(),overflow:TextOverflow.ellipsis))).toList(),onChanged:_busy?null:(v)=>setState(()=>_rootId=v)),
          const SizedBox(height:10),
          FilledButton.icon(onPressed:_busy||!_transferAllowed||_roots.isEmpty?null:_upload,icon:const Icon(Icons.upload_rounded),label:const Text('Choose file and send')),
        ],
        const SizedBox(height:24),const Divider(color:Colors.white12),const SizedBox(height:12),
        const Text('Receive from PC',style:TextStyle(fontSize:20,fontWeight:FontWeight.w700)),
        const SizedBox(height:6),const Text('Search indexed PC files and download a verified copy to this phone.',style:TextStyle(color:Colors.white54,fontSize:12,height:1.45)),
        const SizedBox(height:12),
        if(!_scopes.contains('files.read')||!_scopes.contains('files.transfer'))_notice('Read and transfer permissions required','Request files.read and files.transfer from the PC owner.')
        else _SearchFiles(enabled:_transferAllowed,search:_call,download:_download,formatBytes:_bytes),
        if(_busy)...[
          const SizedBox(height:18),ClipRRect(borderRadius:BorderRadius.circular(20),child:LinearProgressIndicator(value:_progress==0?null:_progress,minHeight:5,backgroundColor:Colors.white12,color:_gold)),
          const SizedBox(height:8),Text(_progressText,textAlign:TextAlign.center,style:const TextStyle(color:Colors.white60,fontSize:12)),
        ],
        AnimatedSwitcher(duration:const Duration(milliseconds:240),child:_error!=null?Padding(key:const ValueKey('err'),padding:const EdgeInsets.only(top:14),child:_notice('Transfer stopped',_error!,error:true)):_success!=null?Padding(key:const ValueKey('ok'),padding:const EdgeInsets.only(top:14),child:_notice('Transfer complete',_success!,success:true)):const SizedBox.shrink(key:ValueKey('none'))),
        const SizedBox(height:16),const Text('25 MB per file. Programs, scripts, shortcuts and macro-enabled files are blocked. Downloads are saved in the KALI Downloads folder inside app storage.',style:TextStyle(color:Colors.white38,fontSize:11,height:1.45)),
      ])),
    );
  }

  Widget _notice(String title,String body,{bool error=false,bool success=false})=>Container(padding:const EdgeInsets.all(13),decoration:BoxDecoration(color:(error?Colors.redAccent:success?Colors.greenAccent:_gold).withValues(alpha:.09),borderRadius:BorderRadius.circular(14),border:Border.all(color:(error?Colors.redAccent:success?Colors.greenAccent:_gold).withValues(alpha:.3))),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[Text(title,style:TextStyle(fontWeight:FontWeight.w700,color:error?Colors.redAccent:success?Colors.greenAccent:_gold)),const SizedBox(height:4),Text(body,style:const TextStyle(color:Colors.white70,fontSize:12,height:1.4))]));
}

class _SearchFiles extends StatefulWidget{
  const _SearchFiles({required this.enabled,required this.search,required this.download,required this.formatBytes});
  final bool enabled; final Future<Map<String,dynamic>> Function(String,Map<String,dynamic>) search; final Future<void> Function(Map<String,dynamic>) download; final String Function(int) formatBytes;
  @override State<_SearchFiles> createState()=>_SearchFilesState();
}
class _SearchFilesState extends State<_SearchFiles>{
  final _query=TextEditingController();List<Map<String,dynamic>> _results=[];bool _busy=false;String? _error;
  @override void dispose(){_query.dispose();super.dispose();}
  Future<void> _search()async{
    if(_busy||!widget.enabled)return;setState(() { _busy=true; _error=null; });
    try{final q=_query.text.trim();final r=await widget.search('files.search',{if(q.isNotEmpty)'query':q,'limit':30,'sort':q.isEmpty?'newest':'relevance'});final raw=r['data'] is Map?r['data']['results']:null;if(raw is! List)throw const FormatException('Invalid file search results.');if(mounted)setState(()=>_results=raw.whereType<Map>().map((v)=>Map<String,dynamic>.from(v)).toList());}
    catch(e){if(mounted)setState(()=>_error=e.toString());}finally{if(mounted)setState(()=>_busy=false);}
  }
  @override Widget build(BuildContext context)=>Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
    TextField(controller:_query,onSubmitted:(_)=>_search(),decoration:const InputDecoration(labelText:'Find a PC file',hintText:'Search by file name or content',prefixIcon:Icon(Icons.search_rounded),border:OutlineInputBorder())),
    const SizedBox(height:8),OutlinedButton.icon(onPressed:_busy||!widget.enabled?null:_search,icon:_busy?const SizedBox(width:16,height:16,child:CircularProgressIndicator(strokeWidth:2)):const Icon(Icons.search_rounded),label:const Text('Search PC files')),
    if(_error!=null)Padding(padding:const EdgeInsets.only(top:8),child:Text(_error!,style:const TextStyle(color:Colors.redAccent,fontSize:12))),
    ..._results.map((f)=>Card(margin:const EdgeInsets.only(top:8),color:_surface,child:ListTile(leading:const Icon(Icons.insert_drive_file_outlined,color:_gold),title:Text(f['name']?.toString()??'File',maxLines:1,overflow:TextOverflow.ellipsis),subtitle:Text('${f['extension']??'file'} · ${widget.formatBytes((f['size'] as num?)?.toInt()??0)}',style:const TextStyle(color:Colors.white54,fontSize:11)),trailing:IconButton(tooltip:'Download and verify',onPressed:!widget.enabled?null:()=>widget.download(f),icon:const Icon(Icons.download_rounded,color:_gold))))),
  ]);
}
class _Cancelled implements Exception{const _Cancelled();}
