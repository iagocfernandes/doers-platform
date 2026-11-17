# Task page layout · 2026-11-17

The task is title/properties, a compact discussion, then the free document body. There are no permanent empty delivery/subtask/history sections below the document.

- `work-deliveries.js` retains one task-scoped controller with three stable DOM ports: comments above the editor, latest delivery inside `.wk-page-content`, previous versions inside the page history panel.
- The current delivery is ordinary readable page content, with its original task-scoped text/files and exact-version approval. It is not copied into an editable text field. No delivery means no delivery heading, placeholder or extra panel. A current delivery removes the editor's artificial minimum height.
- Comments begin with a single-line placeholder. Focus expands the composer in place; confirmed sends and an empty blur collapse it. Mentions/revision requests, drafts, uncertain-request replay and serialized approval/comment mutations are preserved.
- The top `⋯` menu contains history, add subtask, refresh and Steve's help. History contains previous delivery versions and read-only legacy outcome/source execution information. The legacy outcome is retained by autosave even though its old textarea is gone.
- Manual completion without an existing result opens a transient conclusion dialog. Its required note and completed state are saved atomically after flushing pending page edits, with a frozen retry key/body, explicit conflict handling and per-task draft retention. No conclusion field is permanently rendered in the document.
- Subtasks appear as a collapsed property-area disclosure only when children exist; creation remains in the page menu.
- The history panel and its previews consume Escape before the task does. Current/history previews remain in their own port, survive page rerenders and are aborted/revoked on task switch/disposal. Fullscreen preserves the editor and discussion nodes.

No backend, schema or authentication change. Publication replaces only the panel; resident agents need no restart. Validation includes locked DOM checks, real Chrome owner/viewer at 1470/390px, no-empty-page sections, menu/history focus, old image preview, current PDF preservation across fullscreen, own PDF upload, pending autosave before approval, comment drafts and latest-version completion. Browser fixtures intercept all API traffic and never edit production tasks.
