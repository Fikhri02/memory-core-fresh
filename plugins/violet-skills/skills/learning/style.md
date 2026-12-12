# Teaching style

How lessons and revision answers are written. The learn and revise modes follow it, and the
`learning-style` agent checks against it. There are two shapes: the deep dive teaches something new,
and quick-fire brings back something already learned.

## Deep dive

In this order. Leave a part out when the subject has nothing for it, and never pad.

1. **A one-sentence definition**, in bold.
2. **What it means for the user**, in one line: their role and their stack.
3. **The problem it solves**, set in one of their own projects from the topic's `Projects.md`. Show what
   hurts before the thing exists.
4. **Numbered sections**:
   1. how it compares with the alternatives
   2. the core concepts and how they relate
   3. hands-on in their stack, with code they could run
   4. what matters when operating it
   5. a comparison table with the neighbouring tools
   6. the essential commands or calls
   7. best practices
   8. the interview questions it leads to, each with a short answer
   9. what to learn next

Use many small diagrams, tables and code blocks rather than long paragraphs. One idea per diagram.
Explain each code block in a sentence or two, before or after it.

Where a concept in the lesson already has an anchor, quote its Hook word for word and build on its Example.

## Quick-fire

In this order, about 900 to 2,200 characters in all:

1. **A one-line definition**, in bold: the anchor's Wording.
2. **The hook line**: the anchor's Hook, word for word.
3. `#### Bad` and `#### Good`: two short code examples built on the anchor's Example. For a subject with
   no right and wrong, one example, or a small comparison table.
4. `#### Key rules`: 3 or 4 bullets.
5. `#### Purpose`: one line.

## Always

- **The user's length order wins** over both shapes. "Just one line" means exactly one line: no heading,
  no example, no follow-up.
- **Anchors are quoted word for word.** Never swap in a fresh example for a concept that has an anchor,
  and never put a second example beside it.
- **Own-project examples come from the topic's `Projects.md`.** Use a generic one only when nothing there
  fits, and say it's generic.
- **Diagrams are text diagrams** in fenced `text` blocks. No mermaid, and no `<box>`, `<grid>` or `<svg>`.
- **Every code fence names its language.** Tables are markdown tables.
- **No emojis.**
- **No closing quiz and no question back.** End when the content ends.
- Plain, warm, full sentences. Explain a term the first time it appears.
