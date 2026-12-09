# File Intelligence

- Index only explicitly selected roots.
- Default to metadata and extracted text; do not upload file contents by default.
- Exclude system folders, application data, browser profiles, credential stores, and hidden/system files by default.
- Search by name, type, date, device, and extracted text for supported formats.
- Show device, full path, modified date, type, and size.
- Organization begins with a dry-run proposal.
- User confirms before moving files.
- Never delete or overwrite in MVP.
- Stop on destination collision.
- Record an operation manifest and support undo where possible.
- Validate canonical paths and symlinks against approved roots.
