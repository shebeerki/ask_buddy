# 015: Three-pane study workspace and visual refresh, plan

Spec: `./spec.md` · Depends on: 014 (topics, a topic's documents, infinite lists) · No API changes

## Approach
Rebuild the signed-in shell as a CSS grid with three named areas (`sources`, `chat`, `doc`) from
1024 px. The two side panes collapse to 56 px rails. Below 1024 px it falls back to today's
layout from spec 012: a left drawer and a full-screen document sheet. `DocumentViewer` is split
into a `DocumentView` body plus two containers, a `DocumentPane` (grid area) and today's `Modal`
sheet, so the citation highlighting and PDF page logic exist once.

The visual refresh works through tokens: new `--action` / `--on-action` tokens for the
near-black / near-white pill buttons; `Button` `primary` uses them and gets `rounded-full`; the
sage `--brand` stays for links, focus and status. Theme choice (System / Light / Dark) sets
`data-theme` on `<html>`. The CSS follows the usual pattern: dark values under
`prefers-color-scheme: dark` guarded by `:root:not([data-theme="light"])`, and again under
`:root[data-theme="dark"]`.

Rejected: a component library (shadcn) migration. It would be a larger change than the look
needs, and the existing `ui.tsx` primitives cover it.

## Frontend changes
| File | Change |
| --- | --- |
| `src/index.css` | `--action`, `--on-action`, `--action-hover` tokens; dark-mode selectors for `data-theme`; `--pane-rail: 56px` |
| `src/lib/theme.ts` (new) | `useTheme()`: reads/writes `localStorage` (wrapped in try/catch), sets `data-theme`; System by default |
| `src/lib/panes.ts` (new) | Collapsed state of each side pane, remembered on this device (AC-1) |
| `src/components/ui.tsx` | `Button` primary/secondary as pills; `IconButton`; `Menu` (popover with roving focus) for the avatar menu; `Tabs` (Sources / History) with ARIA tabs |
| `src/components/TopBar.tsx` (new) | Logo, topic breadcrumb with the topic switcher (from 014), avatar menu: name, email, usage, theme, Library link, sign out |
| `src/components/SourcesPane.tsx` (new) | Left pane: Sources / History tabs; sources = the topic's documents (infinite, status badges, add button opening the upload picker / topic dialog); History = the topic's chats (infinite, delete) |
| `src/components/DocumentViewer.tsx` | Split into `DocumentView` (body) + `DocumentPane` (right pane, "Back to answer", Esc, focus return) + `DocumentSheet` (today's modal, < 1024 px) |
| `src/pages/AppLayout.tsx` | Grid shell with `TopBar` and the three areas; drawer below 1024 px; landmarks (`aside aria-label="Sources"`, `main`, `aside aria-label="Document"`) |
| `src/pages/ChatPage.tsx` | Greeting by first name in the display serif, topic name and source count, three suggested questions (AC-4); composer as one rounded box with attach inside, scope chip above it opening the topic dialog's picker (AC-5); citations open the pane instead of the modal on wide screens (AC-2) |
| `src/pages/LandingPage.tsx` | Sign-in as a centred card with full-width pill buttons: Google, then "Use email instead" expanding the form (AC-7) |
| `src/pages/DocumentsPage.tsx` | Token and button updates only |

## Testing
No Vitest yet (constitution gap 2), so every AC gets a scripted manual check with Playwright
screenshots at 360, 768, 1024, 1440 and 1920 px, light and dark, saved to the PR.

| AC | Check |
| --- | --- |
| AC-1 | 1440 px: three panes; collapse each, reload, still collapsed |
| AC-2 | Click a citation: pane opens at the page with the highlight; Esc closes it and focus returns to the chip; at 768 px the sheet opens instead |
| AC-3 | History tab lists only the current topic's chats; scroll loads more |
| AC-4 | New chat shows "Hi <first name>", topic name, source count, three suggestions that send when clicked |
| AC-5 | Scope chip text for `all` and `picked`; clicking opens the picker |
| AC-6 | Light/dark screenshots; theme menu switches and survives reload; System follows the OS |
| AC-7 | Signed-out page: card, Google button first, email form expands; errors still inline |
| AC-8 | Spec 012 checks re-run at 360–1920 px (no sideways scroll, 36 px targets, 16 px inputs) |
| AC-9 | Keyboard only: reach every pane, toggle collapse (`aria-expanded` changes), open and close the document; axe run has no serious issues |

## Risks
- **Three panes squeeze the chat at 1024–1279 px.** The document pane opens over the chat column
  (as an overlay pane) below 1280 px and beside it from 1280 px.
- **PDF rendering in a narrow pane.** The viewer already fits the page to its width; check
  readability at 420 px pane width, allow resizing the pane by dragging (min 360 px, max 50%).
- **Visual drift towards the reference product.** The checklist step in T6 compares screenshots
  against the rule in the spec: our name, logo, palette and Lucide icons; no copied wording.
