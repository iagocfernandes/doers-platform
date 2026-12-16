# Task page reference and implementation boundary · 2026-11-17

Requested target: the user's Notion task/database-item page. Reference inspection used the installed Notion app, the supplied screenshots and read-only Notion connector fetches. No Notion page was changed and no private page text was copied into Doers source or fixtures.

## Evidence ledger

- Observed native window: `Chamada para a live com bônus ao vivo`; page body is a continuous column with headings, text and checklist, separate from metadata. Native screenshot matched the user's reference. Native scrolling was unavailable (`noWindowsAvailable`), so the title/properties view relies on the supplied top-of-page screenshot plus connector page structure.
- Read-only Notion fetch of that named page returned distinct `properties` and `content`, a parent data source/schema, `full_width:false`. This proves the reference is a page within a database, not a task form with appended result cards. It does not establish Notion's internal storage/concurrency implementation.
- Official interaction references: https://www.notion.com/help/writing-and-editing-basics and https://www.notion.com/help/intro-to-databases establish the plus/handle/slash conventions and free content below properties.
- REA CLI 6.9.0, installed artifact `/Applications/Notion.app/Contents/Resources/app.asar`, SHA256 `e846348c85398bfb5e24b222b764f0cd7708d102813b21b9fb3d27a3a87b421b`.
- REA manifest Evidence `ev_71c1074ffa871549ab070325d96a3d4cf2467f6a59084057c3dd6a755b400214`: selected package.json declares Notion7.42.1 and main `./.webpack/main`. Full artifact inventory retained; selected-source coverage only.
- REA shell Evidence `ev_37321f41b2006dd5210e0ed8c68dd1ab70de7aa1c56cf15f49519f7badc5c2a1`: selected config.js, client placeholder HTML and windows/tabs preload; 2 parsed JS sources, 3 selected modules, no parse failures. Static syntax only, not runtime editor behavior. Other sources and the editor implementation remain unexamined.
- REA recorded four ASAR/native companion integrity contradictions with explicit `record-and-continue`; those native bytes are observed-untrusted. No native module was executed for the analysis. This evidence does not support a binary authenticity or security conclusion.
- Complete Evidence lives outside Git in `30_operations/notion-task-page-reference-20261117/`. CLI is one-shot; no persistent REA session or engine remained open.

## Product decisions derived from the reference

One page container has a wrapping title, compact editable properties, a free block document and the delivery/review discussion. Fullscreen hides the work list. Execution is a property/menu; delivered tasks lead to review, not another execution.

The document supports paragraphs, three heading levels, lists/checklists, quote, divider, simple tables, PDFs uploaded to the task, and linked task views. Slash and plus insert blocks; block handles move, duplicate or delete, with drag and keyboard-accessible menu actions. Formatting remains accessible. Autosave and local recovery are retained.

Native agent support is a Doers design choice: stable block UUIDs, structured reads, atomic operations with expected revision, trusted task references from the server, exact profile identity and scoped view resolution. Agent deliveries remain immutable versioned evidence with an explicit approval action; editing the page never silently changes the approved delivery version.

This is an implementation of the requested page model and interactions, not a claim of Notion feature parity or shared code. Linked sources currently are the organization's Doers work catalog, including its saved filters, sorting, custom columns and table/board/date-group views. Arbitrary external databases, formulas, real-time CRDT collaboration and the complete Notion block catalog are outside this change.

## Validation

Real Chrome synthetic fixtures exercise slash insertion, stable IDs across splits/moves/duplicates, simple tables, linked table/board/date-group rendering and custom columns, readonly controls, task-scoped flush before linked reads and persistence after reload. Existing desktop/mobile flows cover title, autosave/lost responses/conflicts, own PDFs, agent delivery PDFs, comments and exact-version approval. Backend tests cover revisions, idempotence, trusted context, permission boundaries, legacy descriptions, view filtering and artifact references. No real task was edited to run tests.
