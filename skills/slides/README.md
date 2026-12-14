# Slides

![Six slides built in the Marco Vogt Slides design system: a waterfall, a line chart with a projection, a scatter, a stacked chart, a chart slide with a grey panel, and an agenda.](../../visual-assets/slides/gallery.webp)

Builds a deck in Claude Slides in my design system (or yours, see `SKILL.md`), and measures every slide against that system before I see it. It needs a Claude surface with Artifacts; the check needs Python 3 and Chromium. `SKILL.md` has the details.

## Real use

**The same prompt, a month apart.** On 23 October I asked for "a consulting slide in McKinsey style" on world growth, with no skill. On 23 November I sent the same prompt, word for word, with the skill. Both images are first drafts.

| Before, without the skill | After, with the skill |
|:---:|:---:|
| ![First draft without the skill: a category line above the title, near-black bars, points numbered 1 to 4, a tiny source line.](../../visual-assets/slides/before.webp) | ![First draft with the skill: a navy action title with nothing above it, navy bars, Ø 3.7 at the end of the benchmark line, bold lead-ins, a footer rule with the source.](../../visual-assets/slides/after.webp) |

What changed: no category line above the title, navy instead of black, bold lead-ins instead of numbers where there is no order, "Ø 3.7" labelled on the benchmark line, a readable footer with the source.

**The check catches what the eye misses.** `scripts/check.py` renders every slide at 1920 × 1080 and measures it against the design system's tokens. Each fault comes back with its name and its numbers, so the model fixes it before I look. Its test slide has three planted faults, and the check names each one:

![The check's test slide with three marked faults: a title line 12 px too wide, a note's rule 168 px wider than its text, and panel text cut off at the bottom of its box. Below, the three errors as the check reports them.](../../visual-assets/slides/check-catches.webp)

Run on the 13 slides of a deck from October, it names 17 faults.

## License

[MIT](LICENSE). Fonts: Newsreader and Inter, SIL Open Font License.
