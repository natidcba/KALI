from . import apps, files, media, organize, system, transfer, web

HANDLERS = {
    "device.get_status": system.get_status,
    "device.list_applications": apps.list_applications,
    "device.open_application": apps.open_application,
    "device.open_url": web.open_url,
    "media.open_in_app": media.open_in_app,
    "files.find_and_open": files.find_and_open,
    "files.download_info": transfer.download_info,
    "files.download_chunk": transfer.download_chunk,
    "files.upload_begin": transfer.upload_begin,
    "files.upload_chunk": transfer.upload_chunk,
    "files.upload_finish": transfer.upload_finish,
    "files.upload_cancel": transfer.upload_cancel,
    "files.list_roots": files.list_roots,
    "files.search": files.search,
    "files.preview": files.preview,
    "files.open": files.open_file,
    "files.plan_organization": organize.plan,
    "files.apply_organization": organize.apply,
    "files.undo_organization": organize.undo,
}
SUMMARIZERS = {
    "files.upload_begin": transfer.summarize_begin,
    "files.apply_organization": organize.summarize_apply,
    "files.undo_organization": organize.summarize_undo,
}
