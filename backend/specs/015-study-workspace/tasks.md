# 015: Three-pane study workspace and visual refresh, tasks

Rules: one task at a time, each ends with `tsc` green and its manual check done (screenshots in
the PR). Tick with `- [x]`.

Built ahead of spec 014 on 2026-12-08 at the owner's request ("create the new designs"). Until
014 lands, the left pane and the scope chip show **all documents**; the topic parts are T7.

- [x] T1 Tokens, theme and primitives (ACs: AC-6)
    - `--action` tokens, `data-theme` dark mode, `lib/theme.ts`, pill `Button`
    - Fixed on the way: `.prose-study` lost to `.prose` (layer order), so answers were unreadable in dark mode
- [x] T2 Shell: top bar and collapsible left pane (ACs: AC-1, AC-8, AC-9)
    - `AppLayout.tsx` (top bar, avatar menu with usage, theme, library, sign out), `lib/panes.ts`, drawer below 1024 px
- [x] T3 Sources pane with Sources / History tabs (ACs: AC-1, AC-3)
    - `SourcesPane.tsx`; all documents (up to 100, then a Library link) until 014
- [x] T4 Document pane (ACs: AC-2, AC-9)
    - `DocumentViewer` `variant="pane"`: beside the chat from 1280 px, over it at 1024–1279 px, sheet below; Esc and focus return
- [x] T5 Chat: greeting, composer, scope chip (ACs: AC-4, AC-5)
- [x] T6 Sign-in card (ACs: AC-7)
    - Checked with Playwright against a mocked API at 390, 1280 and 1440 px, light and dark; no sideways scroll at 390 px
- [ ] T7 Topic parts, after spec 014 T8 (ACs: AC-3, AC-5)
    - Topic switcher in the top bar breadcrumb; Sources = the topic's documents; History filtered by topic; scope chip opens the topic's picker; infinite lists
- [ ] T8 Remaining checks, then set the spec to Done (ACs: AC-8, AC-9, all)
    - Drag to resize the document pane (plan, Risks); axe run; screenshots at 768, 1024 and 1920 px; real backend; real phone
