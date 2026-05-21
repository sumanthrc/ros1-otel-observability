# HTML Creator Prompt Patterns

Use the matching section after classifying the request. Tailor the content, nouns, and context sources to the user's prompt instead of copying these patterns literally.

## Planning, Specs, And Exploration

Goal: help the user compare choices, review a plan, and keep the implementation context alive.

Pattern:

```text
Create a self-contained HTML artifact for [problem]. Start with a compact executive summary, then show [N] distinct approaches in a comparison grid with tradeoffs, risks, and when each approach wins. Expand the recommended path into an implementation plan with mockups or structural sketches, a data/control-flow diagram, important code snippets or pseudocode, acceptance criteria, and verification steps. Make it easy to scan and use as a reference for a later implementation session.
```

Include:

- Side-by-side option cards or table.
- Explicit tradeoff labels.
- Flow diagram, dependency map, or sequence diagram.
- Implementation checklist and verification checklist.
- Open questions and decision log.

## Reports, Research, And Learning

Goal: make a topic understandable in one reading.

Pattern:

```text
Create a single self-contained HTML explainer for [topic/audience]. Synthesize the provided sources and local context. Include a visual mental model, a flow or architecture diagram, 3-4 annotated key examples or code snippets, the main concepts in plain language, common gotchas, and a short "what to inspect next" section. Optimize for someone reading it once and needing to remember the shape of the system.
```

Include:

- "At a glance" summary.
- Concept map or process diagram.
- Annotated examples.
- Gotchas, failure modes, and misconceptions.
- Source/context notes.

## Code Review And Understanding

Goal: make diffs, modules, and risk visible.

Pattern:

```text
Create an HTML artifact that reviews [PR/diff/module]. Render the actual relevant diff or code excerpts with inline margin annotations. Group findings by severity, explain the subsystem behavior with a flowchart, and call out tests, regressions, concurrency/state risks, and follow-up questions. Assume the reader is not fully familiar with [focus area].
```

Include:

- File/module map.
- Annotated diff or code panels.
- Severity-coded findings.
- Data/control-flow diagram for the risky behavior.
- Test coverage and missing-test section.

## Design And Prototypes

Goal: explore visual and interaction choices quickly.

Pattern:

```text
Create a self-contained HTML prototype for [component/interaction]. Show several variations or states, then provide controls such as sliders, toggles, color pickers, or segmented options to tune the behavior live. Include a copy button that exports the selected parameters as JSON, CSS variables, or a prompt. Make the prototype responsive and focused on the component itself.
```

Include:

- Multiple visible variants or states.
- Interactive controls tied to the preview.
- Copy/export of chosen parameters.
- Motion controls for animation duration/easing/delay when relevant.
- Clear labels for tradeoffs, not marketing copy.

## Custom Editing Interfaces

Goal: create a disposable interface that turns hard-to-describe edits into structured output.

Pattern:

```text
Create a one-file HTML editor for [data/task]. Represent each item in a manipulable UI such as draggable cards, grouped forms, editable rows, or side-by-side panels. Validate constraints live, highlight dependencies or conflicts, and add an export button that copies [JSON/Markdown/diff/prompt] containing only the final decisions or changed values.
```

Include:

- Purpose-built controls for the data shape.
- Search/filter/sort when the item count is large.
- Validation and dependency warnings.
- Export button for the result.
- Reset or sample-state controls when useful.

## General HTML Artifact

Goal: convert a broad request into a useful visual document.

Pattern:

```text
Create a polished, self-contained HTML artifact for [request]. Use layout, tables, diagrams, and navigation where they make the output easier to inspect than Markdown. Keep it portable, responsive, and focused on the user's working goal.
```

Include:

- Summary first.
- Clear sections and local navigation.
- Visual representation of relationships or workflow.
- Any task-specific interaction that helps the user inspect, compare, or export decisions.
