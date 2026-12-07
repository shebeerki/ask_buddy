# 012: Responsive layout for phones, tablets and large screens

Status: In progress · Owner: Shebeer · Date: 2026-12-07 · Approved in chat on 2026-12-07
("create the frontend design responsive for all devices, for small devices and large ones") ·
Tasks: [tasks.md](tasks.md)

## Problem
Screenshots at 360, 414, 768, 1280 and 1920 px wide (API served from fixtures) showed:
document names collapse to nothing in the Library table on phones and tablets; source cards are
cut off on phones when an answer has a table or code block; code blocks are unreadable at every
size; chats can't be deleted on touch screens (the button appears on hover only); the document
viewer header squeezes the file name on phones; the Library title collides with its live badge.

## Acceptance criteria
- **AC-1** No page scrolls sideways at 360–1920 px; wide answer content (tables, code) scrolls
  inside its own box.
- **AC-2** Library: below 768 px each document is a card (name, status, size, passages, actions);
  from 768 px a table whose Name column takes the free width and truncates; less important
  columns appear as space allows.
- **AC-3** Every action is reachable by touch: chat delete is always visible where there is no
  hover; touch targets are at least 36 px on small screens.
- **AC-4** Inputs are 16 px on small screens (iOS Safari doesn't zoom in on focus); the app uses
  the dynamic viewport height and safe-area insets, so the composer stays above the browser bar
  and the iPhone home indicator.
- **AC-5** The document viewer is a full-screen sheet on phones, with the file name on its own
  line; the delete dialog stays a centred card.
- **AC-6** Phones get a "New question" button in the top bar; toasts appear at the top on phones
  instead of over the composer.
- **AC-7** Large screens use the space: wider reading column and library from 1536 px.

## Out of scope
Dark-mode review, landscape-phone specific layouts, a native app shell.
