---
name: html-creator
description: Create polished, self-contained HTML artifacts from user requests. Use when Codex is asked to make an HTML file, HTML artifact, visual spec, implementation plan, comparison grid, code review explainer, design prototype, interactive tuning UI, research/learning explainer, report, dashboard-like readout, or custom editor/export interface. Dynamically choose blog-inspired artifact patterns for planning, learning, code review, design prototyping, reports, and custom editing workflows.
---

# HTML Creator

## Overview

Use this skill to turn a user request into a readable, shareable, and optionally interactive HTML artifact. Prefer HTML when the output benefits from layout, tables, diagrams, annotations, mockups, stateful controls, visual comparison, or export buttons.

The source inspiration is the Claude blog post "Using Claude Code: The unreasonable effectiveness of HTML": use HTML to increase information density, make large outputs easier to navigate, keep humans engaged, and create throwaway task-specific interfaces.

## Workflow

1. Classify the user's request into one primary artifact mode:
   - `planning`: specs, implementation plans, option exploration, architecture/design alternatives.
   - `learning`: explainers, research reports, status reports, incident reports, "help me understand".
   - `code-review`: PR review, code walkthrough, diff explanation, subsystem understanding.
   - `prototype`: visual design, component behavior, animation tuning, interaction exploration.
   - `editor`: sortable tickets, config editors, prompt/template tuning, annotation, dataset curation.
   - `general`: any request that asks directly for an HTML page without a clearer mode.
2. Read `references/prompt-patterns.md` for the selected mode before creating the artifact or writing a tailored prompt.
3. Gather task-local context:
   - Read relevant local files, diffs, docs, data, or examples.
   - Use web browsing only when the user asks for current or external information.
   - Do not invent concrete facts about code, data, or source material; mark unknowns as unknown.
4. Decide whether the user wants:
   - An actual `.html` file: create it in the requested location, or choose a clear local filename.
   - A reusable prompt: output a tailored prompt that asks another agent to create the HTML artifact.
5. Build a single self-contained HTML file unless the user requests an app or multi-file project.
6. Verify locally when possible:
   - Open in a browser or run a lightweight server when needed.
   - Check layout at desktop and mobile widths for clipping, overlap, unreadable text, broken controls, and console errors.

## Artifact Standards

Make the artifact useful as a working surface, not a decorative document.

- Use semantic HTML with inline CSS and JavaScript for portability.
- Prefer high-density layouts: tables, grids, tabs, sidebars, anchors, and compact summaries.
- Use SVG, Canvas, or CSS diagrams for flows, timelines, dependency graphs, and architecture maps.
- Add navigation for long artifacts: sticky table of contents, tabs, section links, filters, or search.
- Include source/context notes for claims that come from files, git, logs, web pages, or user-provided data.
- Add interactive controls only when they tighten the user's loop: sliders, toggles, drag-and-drop, editable fields, comparison filters, copy buttons, or export buttons.
- For editor artifacts, always include an export action such as `copy as JSON`, `copy as Markdown`, `copy diff`, or `copy prompt`.
- Keep styling restrained and task-specific; avoid generic landing-page composition unless the user explicitly asks for a landing page.
- Ensure responsive behavior without viewport-scaled font sizes.

## Mode Selection

Use the user's wording to choose the mode, then tailor from the reference file:

- Planning: "plan", "spec", "explore options", "compare approaches", "mockups", "architecture", "implementation".
- Learning: "explain", "teach", "understand", "research", "report", "how does this work", "status", "incident".
- Code review: "review PR", "diff", "annotate", "walkthrough", "findings", "backpressure", "module".
- Prototype: "prototype", "component", "animation", "design system", "slider", "tune", "interaction".
- Editor: "prioritize", "reorder", "bucket", "edit config", "feature flags", "prompt tuning", "annotate", "curate".

When multiple modes apply, combine them deliberately. For example, a learning artifact about code can use `learning` structure plus `code-review` snippets and annotations.

## Output Guidance

For actual files:

- Use a descriptive filename such as `implementation-plan.html`, `rate-limiter-explainer.html`, `pr-review.html`, or `config-editor.html`.
- Keep all CSS and JS inline unless the user asks for framework code.
- Prefer plain browser APIs over build tooling for one-off artifacts.
- Include a small "How to use this artifact" note only when interactions are not obvious.

For tailored prompts:

- Preserve the user's goal and constraints.
- Name the selected mode.
- Specify the concrete sections, diagrams, controls, and export behavior expected.
- Ask for a single self-contained HTML file unless a multi-file app is necessary.
