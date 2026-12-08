# 015: Three-pane study workspace and visual refresh

Status: In progress · Owner: Shebeer · Date: 2026-12-08 · Approved in chat on 2026-12-08 ·
Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md) · Requested in chat (layout and restyle, from reference screenshots in `designs_alice_ai/`) · Depends on: 014 (topics)

## Problem
The chat is a single column with a chat-history sidebar. While reading an answer the student
can't see which documents are being searched, and opening a citation covers the chat with a
modal. The reference screenshots show a calmer study layout: sources on the left, the
conversation in the middle, the open document beside it.

The screenshots are a reference for layout and feel only. AskBuddy keeps its own name, logo,
palette and icons (Lucide). No copied brand assets, illustrations, mascot or wording.

## User stories
- **US-1** As a student, I want to see the topic's sources next to the chat, so I know what the
  answer is drawn from.
- **US-2** As a student, I want a cited passage to open beside the answer, so I can read both.
- **US-3** As a student, I want a calm, readable layout on any screen size.

## Acceptance criteria
- **AC-1** (US-1) From 1024 px wide the chat page has three panes: left, the topic switcher and
  the topic's sources (spec 014), with an add button and each document's status; centre, the
  conversation; right, the document panel. Both side panes collapse to a thin rail and remember
  that choice on this device.
- **AC-2** (US-2) Clicking a citation opens the document in the right pane at the cited page,
  with the passage highlighted and a "Back to answer" control. Below 1024 px it opens as today's
  full-screen sheet (spec 012 AC-5).
- **AC-3** (US-1) The chat history moves to a "History" tab next to the sources list in the left
  pane, filtered to the current topic, with infinite scroll (spec 014 AC-11).
- **AC-4** (US-3) An empty chat greets the user by first name in the display serif ("Hi Asha,
  what are we studying?"), shows the topic's name and source count, and offers three suggested
  questions.
- **AC-5** (US-3) The composer is one rounded box with the attach button inside it and a chip
  above it showing the scope ("All documents" or "3 documents in Biology"). Clicking the chip opens
  the topic's document picker.
- **AC-6** (US-3) Visual refresh, applied through the tokens in `index.css` so dark mode follows:
  primary buttons become near-black (light mode) or near-white (dark mode) pills; cards use 1 px
  borders and no shadow at rest; the top bar holds the logo, a topic breadcrumb, and the avatar
  menu (name, email, usage, theme, sign out). The sage brand colour stays for links, focus rings
  and status.
- **AC-7** (US-3) The sign-in screen is a centred card with full-width pill buttons ("Continue with
  Google", then email), over the landing page.
- **AC-8** (US-3) Spec 012 still holds: no sideways scroll at 360–1920 px, touch targets at least
  36 px, 16 px inputs on phones. Below 1024 px the left pane is a drawer from the top bar.
- **AC-9** Keyboard and screen readers: panes are landmarks with labels; collapse toggles have
  `aria-expanded`; Esc closes the right pane and returns focus to the citation that opened it.

## Scope
In scope: `AppLayout`, `ChatPage`, `DocumentViewer` (as a pane), `LandingPage` sign-in, `ui.tsx`
components and `index.css` tokens. No API changes beyond spec 014.

Out of scope: a right-hand "study tools" panel (quizzes, flashcards, podcasts), command-K search,
feedback and invite buttons, onboarding tour.

## Resolved questions (defaults approved 2026-12-08)
- [x] Keep the Library as its own page, or only the left pane? Default: keep `/documents` for bulk
  work (upload many, delete, search); the pane is for the current topic.
- [x] Dark-mode toggle in the avatar menu, or follow the system only (today)? Default: add
  System / Light / Dark in the menu.
