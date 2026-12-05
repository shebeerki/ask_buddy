# Frontend Redesign Prompt — EdTech Study Companion

Paste the **Master prompt** into any AI design/UI tool. Below it are short add-ons
tuned for specific tools, and a checklist for comparing what each tool produces.

---

## Master prompt (copy everything between the lines)

---

You are a senior product designer and front-end engineer. Redesign the web app
described below as a modern, polished website for an **EdTech startup**. It must
feel like a 2026 learning product (think the quality bar of Linear, Notion,
Duolingo's friendliness, Khanmigo/NotebookLM's study focus) — not a generic
"AI chatbot" template.

### The product
An AI study companion. Learners upload their own study material (lecture notes,
textbook chapters, papers — PDF, Markdown, plain text, up to ~20 MB each) and ask
questions in plain language. The AI answers **only from their material**, streams
the answer word by word, and **cites the exact passages** it used, so students can
verify and go back to the source. Every conversation is saved so they can resume
studying later.

Working name: **"Lumen"** (placeholder — keep the brand easy to swap).
Tagline idea: "Study smarter with answers from your own notes."

### Audience
- Primary: university and senior-school students (17–25), revising for exams.
- Secondary: self-learners and professionals doing certifications.
- Also visited by: teachers, and investors/partners judging the startup.

### Pages and screens to design
1. **Marketing landing page** (signed-out)
   - Sticky nav: logo, Features, How it works, For educators, Pricing, Sign in, primary CTA "Start studying free".
   - Hero: clear headline, sub-headline, primary + secondary CTA, and a product
     visual (an animated or static mock of a question being answered with
     highlighted citation chips that link to a document page).
   - Social proof strip (university/school logos as placeholders, "Loved by 10,000+ students" style stat — mark as placeholder).
   - "How it works" in 3 steps: Upload notes → Ask anything → Get cited answers.
   - Feature grid (keep these real capabilities): hybrid search (keyword + meaning,
     explain simply as "finds the right page even when you don't know the exact word"),
     live streaming answers, source citations, saved study sessions.
   - Use-case section: exam revision, understanding a dense paper, quick recap before class.
   - Trust section: "Answers come from your files, not the internet"; privacy note.
   - Testimonials (placeholder), pricing teaser (Free / Student Pro / Schools), FAQ accordion, final CTA, footer.
2. **Auth**: sign in / create account (email + password, full name on sign-up,
   "Continue with Google" button). Can be a modal, split-screen page, or card.
   Include inline error states.
3. **App shell** (signed-in)
   - Left sidebar: logo, "New question" button, nav (Study / Library), recent
     study sessions grouped by Today / This week / Earlier, each with delete on hover
     (with inline confirm), user avatar + name + email, token-usage button, sign out.
   - Collapsible to a drawer on mobile.
4. **Study chat screen**
   - Empty state: friendly greeting ("What are we learning today?"), 3–4 suggested
     prompts (e.g. "Summarise chapter 3", "Quiz me on key terms", "Explain this like I'm new to it").
   - If no documents uploaded yet: empty state that guides the learner to upload first.
   - Message thread: learner bubbles vs. AI answers rendered as rich Markdown
     (headings, lists, tables, code). Streaming caret while answering.
   - **Citations**: numbered chips inline/under each answer; clicking opens a side
     panel or popover with the document name, page/section and the quoted passage.
   - States: streaming, stopped by user ("Stopped."), failed (retry), interrupted.
   - Composer: auto-growing textarea, Send button, Stop button while streaming,
     Enter to send / Shift+Enter for newline hint.
5. **Library (documents) screen**
   - Drag-and-drop upload zone with accepted formats + size limit, upload progress bar.
   - Documents list/grid with name, type, size, date, and status badge:
     pending / processing / indexed / failed (with reason). Pagination.
   - Delete with confirmation. Empty state.
6. **Usage panel** (popover or modal): tokens used split into "Answers",
   "Question embeddings", "Document embeddings", with totals. Make it readable for a
   non-technical student (e.g. a simple bar or meter), not a raw table.
7. Global toasts for success/error notifications.

### Visual direction
- Modern, warm and optimistic — learning should feel encouraging, not corporate.
- **Light mode by default with a polished dark mode** (the current app is dark-only).
- Suggested palette: deep indigo/violet primary, a warm accent (amber or coral) for
  highlights and progress, soft neutral backgrounds; WCAG AA contrast everywhere.
- Typography: a characterful display font for headlines (e.g. "Bricolage Grotesque",
  "Cal Sans" or "Instrument Serif" for accents) + "Inter" or "Geist" for UI text.
- Generous whitespace, 12–20 px radii, subtle borders over heavy shadows,
  a few tasteful gradients/grain or mesh backgrounds on the landing page only.
- Micro-interactions: hover lifts, citation chip highlight, smooth streaming,
  skeleton loaders, reduced-motion support.
- Icons: Lucide. Illustrations: simple, abstract, education-themed (no stock photos of people).

### Technical constraints (so the design can be implemented in the existing app)
- Stack: **React 19 + TypeScript + Vite + Tailwind CSS v4** (CSS-first `@theme`
  tokens), `@tailwindcss/typography` for Markdown, `lucide-react` icons,
  `react-router-dom` v7, TanStack Query. Components compatible with **shadcn/ui** are fine.
- Routes: `/` (landing + auth), `/auth/callback`, `/chat/:sessionId?`, `/documents`.
- Fully responsive: 360 px mobile → 1440 px desktop. Keyboard accessible,
  visible focus rings, proper ARIA on tabs, dialogs, and icon buttons.
- Deliver design tokens (colors, type scale, spacing, radii, shadows) as a
  Tailwind v4 `@theme` block, and reusable components: Button, Input, Card,
  Badge (document status), Alert, Avatar, Spinner/Skeleton, Toast, Citation chip,
  Message bubble, Upload dropzone, Sidebar item.
- Use realistic placeholder content; clearly mark invented stats/testimonials as placeholders.

### Deliverables
1. The landing page and all app screens above, desktop + mobile.
2. Light and dark variants.
3. A short design-system summary (tokens + component list).
4. Code in React + Tailwind v4 if the tool generates code.

---

## Tool-specific add-ons

Append the relevant line(s) to the master prompt.

| Tool | Best for | Add-on to paste |
|---|---|---|
| **v0 (Vercel)** | React + Tailwind + shadcn code you can port directly | "Generate as Next.js-free React components (Vite), Tailwind v4, shadcn/ui. Start with the landing page; I'll ask for the app screens next." |
| **Lovable** | Full clickable multi-page app quickly | "Build all routes with mocked data and fake streaming (setInterval) so I can click through the whole flow. No backend/Supabase." |
| **Bolt.new** | Running prototype in browser | "Use Vite + React + TS + Tailwind v4. Mock the API in `src/lib/mock.ts`." |
| **Google Stitch** | Fast visual exploration, multiple directions | "Give me 3 distinct visual directions for the landing page and the chat screen: (a) playful/friendly, (b) calm academic/editorial, (c) bold tech-startup." |
| **Figma Make / Figma AI** | Editable design files for handoff | "Create frames for desktop (1440) and mobile (390) for every screen, using auto-layout and a shared component library + variables for light/dark." |
| **Framer AI** | Marketing site only, with animation | "Only the marketing landing page. Add scroll-triggered reveal animations and an animated hero mock of a cited answer." |
| **Relume** | Sitemap + wireframes for the marketing site | "Produce the sitemap and wireframes for the marketing site; app screens are out of scope." |
| **Claude (artifacts / Claude Code)** | Implementing the chosen direction in this repo | "Here is the design I picked [attach screenshot]. Apply it to the existing files in `frontend/src` without changing API calls or routes." |

**Suggested workflow:** explore looks in Stitch / Framer → pick one direction →
generate code in v0 or Lovable → bring the chosen screens back to Claude Code to
apply them to this codebase (keeping `src/lib/api.ts`, `sse.ts`, `AuthProvider`
and routing intact).

---

## Comparison checklist (score each tool 1–5)

- [ ] Feels like an **education** product, not a generic AI chat template
- [ ] Landing page clearly explains the value in < 5 seconds
- [ ] Citations are prominent and easy to verify
- [ ] Empty states and onboarding (no documents yet) are handled
- [ ] Document status badges (pending / processing / indexed / failed) are clear
- [ ] Light + dark mode both look good
- [ ] Mobile layout works (sidebar drawer, composer, citations panel)
- [ ] Accessibility: contrast, focus states, labels
- [ ] Output is portable to React 19 + Tailwind v4 with little rework
- [ ] Design tokens/components are consistent across screens
