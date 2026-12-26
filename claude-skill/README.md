# CodeTwin for Claude Code

[Download the skill](../releases/CodeTwin-Claude-Skill.zip) · [Command instructions](SKILL.md) · [Desktop hooks](desktop-hooks/)

Use `/codetwin` to save checkpoints, spot changes outside a request, and preview a fix for a failing Python, Java, JavaScript or TypeScript test.

## Try it

1. Install Node.js 18+ and Python 3.11+. Download the ZIP above and extract its entire `codetwin` folder into your project's `.claude/skills/` directory. The ZIP includes the shared runtime.
2. Start Claude Code in the project and run `/codetwin demo`. The demo uses a bundled checkout example.
3. For your own project, select files using relative paths, including any local imports. Built-in Python and Java recovery requires root-level files. Python uses `test_*.py`. Java uses standalone `*Test.java` classes with a main method and assertions (JDK 17+).

| When | Example command |
| --- | --- |
| Before editing | `/codetwin start pricing.py checkout.py test_checkout.py` |
| After changing the coupon logic | `/codetwin review pricing.py:coupon_discount` |
| To save that change | `/codetwin checkpoint` |
| To inspect previous checkpoints | `/codetwin status` |
| If a later change breaks a test | `/codetwin recover` |
| To forget this project's saved history | `/codetwin forget` |

For Java, try `/codetwin start Pricing.java PricingTest.java` in a copy of the [sample project](../java-demo/). Use `/codetwin checkpoint` between edits. With your approval, `/codetwin recover` runs the tests and previews a repair. Java replay covers simple single-line returns and assignments in uniquely named methods.

For [JavaScript](../js-demo/) or [TypeScript](../ts-demo/), use Node 22.18+ and standalone files. Run `/codetwin start pricing.ts pricing.test.ts` or the equivalent with `.js`. Save checkpoints between changes, then run `/codetwin recover` to preview a repair. Use top-level named `node:test` cases with assertions and explicit extensions on relative imports. TypeScript runs with types stripped. This checks runtime behavior only. The temporary copies do not include project packages or build configuration.

For an [npm project with React](../react-demo/), choose a runner installed in that project. For example, run `/codetwin start --runner vitest src/checkout/Delivery.tsx tests/delivery.spec.tsx`. Replace `vitest` with `jest` for Jest. Select the local files needed by the tests. CodeTwin runs the selected .test and .spec files with a temporary Node configuration and the project's installed dependencies. JSX and TypeScript in Jest require a local TypeScript installation. Browser environments, custom setup scripts and alias configurations are outside this version.

For a mixed project, try `/codetwin start Pricing.java cart.js coupon.ts`. After an edit, run `/codetwin review Pricing.java:coupon` to check for changes outside that method. Java, JavaScript and TypeScript caller matches are estimates based on names.

The skill saves selected source files under `~/.codetwin/cli`. Recovery asks permission to run your tests in temporary copies and shows a preview. Your source files stay unchanged.

## Automatic tracking

For automatic attribution of Claude's Edit and Write calls, use [CodeTwin Desktop](../releases/CodeTwin-Desktop.zip). Start recording, choose **Link Claude**, and run the copied command in the project folder. The desktop app uses [session hooks](desktop-hooks/) and keeps its own recording history.

## Source and checks

[codetwin.js](codetwin.js) implements the commands. The [project entry point](../.claude/skills/codetwin/) lets Claude Code discover the skill in this checkout. Keep both copies of `SKILL.md` in sync.

Run these commands from the repository root. The first builds the [portable ZIP](pack_skill.py) and tests it outside the checkout.

```sh
python -B claude-skill/skill_checks.py
node claude-skill/desktop-hooks/claude-evidence-test.js
node claude-skill/desktop-hooks/claude-test.js
```
