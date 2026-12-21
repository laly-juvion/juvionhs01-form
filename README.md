# JHS-6 follow-up form

This repository holds two things for the JHS-6 study:

1. **The participant follow-up form**, a single web page that participants fill in at each assessment point.
2. **The plotting script**, which turns the exported answers into charts for the study team.

## The form

- Live at **https://juvionhs01-form.vercel.app**
- Source: [index.html](index.html), one self-contained page with its own styles and scripts. The logos are in [assets/](assets/).
- The form is in French and English, with a language switch at the top.
- Answers are sent to Formspree (`https://formspree.io/f/xgojnzok`). The study team exports them from there as a CSV.
- [Juvion_Feedback_Form_Baseline_J0_v2.docx](Juvion_Feedback_Form_Baseline_J0_v2.docx) is the original Word version of the questionnaire.

What participants enter:

- **Participant ID**: the `P` is fixed, and they type 2 or 3 digits (for example `07` or `128`).
- **Assessment point**: Baseline (Day 0), Day 7, 14, 21, 28, 42, 56, or Follow-up (Day 60+).
- Name, date, sex, and whether 10 or fewer sticks remain.
- For each of the four sections (Movement & Mobility, Energy & Fatigue, Strength & Muscle Endurance, Mood & Well-being), how things changed, on a scale from −2 (much worse) to +2 (much better).

### Changing the form

Edit `index.html` and push to `main`. Vercel deploys every push to `main` automatically, so the live form changes within about a minute. To preview locally first:

```
python -m http.server 8000
```

Then open http://localhost:8000.

## The charts

[scripts/plot_satisfaction.py](scripts/plot_satisfaction.py) reads the exported answers and draws, for each of the four sections, how every participant's answers change over the assessment points. It writes:

- an **interactive HTML page** with an "average change over time" overview, one dot per participant, group box plots and means, and filters to show or hide participants and assessment points. It has light and dark themes and a data table.
- **PNG images** for reports and slides, either all four sections together or one per section. Both the dot plots and the "average change over time" line plots are saved; the line plots have `_trend` in their file name. `refresh_plots.cmd` stops the line plot images at Day 28 (`--trend-until 28`). The HTML page also opens with only the days up to Day 28 ticked (`--page-until 28`); the later days can be ticked on the page.

### Updating the charts after a new export

1. Export the answers from Formspree as a CSV.
2. Save it as `form_answers/juvionhs01_satisfaction_form_answers.csv`, replacing the old one.
3. Double-click [scripts/refresh_plots.cmd](scripts/refresh_plots.cmd).
4. Open or refresh `form_answers/plots/JHS-6_FB_answers_from_participants.html` in a browser.

The answers CSV and the `form_answers/plots/` folder are **not committed** (see [.gitignore](.gitignore)), because they contain participant data. They stay on your computer only.

### Requirements

Python 3 with `matplotlib` (`pip install matplotlib`). The HTML page needs no extra libraries. You only need `matplotlib` for the PNG images.

### How the data is cleaned

The script never changes the CSV. It only decides what gets drawn:

- **Participant IDs are normalized.** `52` becomes `P52`, and a letter `o` typed for a zero becomes `0` (`Poo` becomes `P00`).
- **Repeated answers** for the same participant and assessment point (Day 0 to Day 56) count once. The most recently submitted answer wins.
- **Day 60+ follow-ups are not duplicates.** Each participant's Day 60+ answers are numbered by submission date as `Day 60+ #1`, `#2`, and so on.
- **Excluded participants.** `refresh_plots.cmd` leaves out the test submission `Juvion-001` and participant `P01`. To change this, edit the `OPTIONS` line in that file.
- **Small groups.** A group mean is drawn only when at least 2 people answered, and a box plot only when at least 3 did. In the overview, points with a single answer appear as a dashed line marked `n=1`.

### Running the script by hand

```
python scripts/plot_satisfaction.py --days all --exclude Juvion-001 P01
python scripts/plot_satisfaction.py --per-section --format png
python scripts/plot_satisfaction.py --help
```

Useful options:

| Option | What it does |
| --- | --- |
| `--days 14 28 42 56` or `--days all` | which assessment points are shown when the page opens |
| `--exclude ID …` | leave participants out of the charts |
| `--format png\|html\|both` | what to write |
| `--per-section` | one image per section instead of one with all four |
| `--theme dark` | dark theme for the PNG (the HTML page has both) |
| `--table` | also print the plotted values in the terminal |

## Repository layout

```
index.html                     the live form
assets/                        logos used by the form
scripts/plot_satisfaction.py   builds the charts
scripts/refresh_plots.cmd      one-click chart refresh (Windows)
form_answers/                  exported answers and generated charts (local only, not committed)
```
