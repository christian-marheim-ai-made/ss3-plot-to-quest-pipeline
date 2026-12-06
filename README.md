# Plot-to-quest pipeline

Turn an authored quest outline into structured objectives and dialogue. The workbench lets you review the
results before the compiler writes quest and text files. Story Loom can run the optional model stages locally.

## Try the demo

With Python 3.12 or later, from this directory run:

```sh
python -B examples/run_demo.py
```

The demo uses scripted responses and needs no GPU, model download, or external game engine. It creates a new run
under `natural/runs/` and compiles it in play-only mode under `natural/out/`. The demo starts from
the [Lantern Keeper quest](natural/inputs/lantern/quest-1.md).

To browse the generated quest, run `python -B workbench/server.py` and open
[the local workbench](http://127.0.0.1:8772/). Use Prose to review steps and dialogue, and Runner to inspect compiler
output. The workbench and Story Loom servers are intended for local use.

## Connect your own project

- Copy the demo input files to a new quest key under `natural/inputs/`. The `.md`, `-plot.md`, and `-lists.tsv`
  files supply the approved parts, the story outline, and the allowed keys. Keep real inputs in your own working copy.
- Follow the [Story Loom setup](docs/INSTALL.md) to run with models. Run `python -B natural/tools/run_script.py --help`
  for project, model-run approval, and output options. Put workbench runs under `natural/runs/`.
- The included [quest vocabulary](docs/quest-words.md) covers the demo. To integrate with an engine, supply its
  vocabulary and asset IDs in `natural/inputs/catalogue-map.tsv`. The built-in checker is a stub. A separate
  engine adapter can be configured through `QUEST_ADAPTER`, and a separate player preview through `QUEST_EDITOR`.

## Story Loom

Story Loom writes a story with an AI model that runs on your own computer.
You say what should happen in a chapter; the model plans the chapter and
then writes it, one part at a time. Nothing is sent to or fetched from the internet.

> 🎬 **See it in action:** [Basic usage](docs/USAGE.md) — a video and a
> sketch of how a chapter goes from your idea to finished prose.

## How it works, in one minute

1. **You say what happens.** A few sentences of plot instructions for a
   chapter.
2. **The model plans.** It writes the chapter's plot, divided into parts,
   and you keep it or ask for another.
3. **The model writes.** One part at a time, each from its own plan and
   from everything written before it. Don't like a part? Ask for another
   version and choose the one that counts.
4. **You take it with you.** Download the finished story as a text or
   Markdown file.

Along the way you can steer it — shown here with Peter the Parrot, who
flies from South America to England:

**Datamine** what is already written — an earlier story, or this one so
far — and let what you find guide the next part.

![Datamine: learn from what is already written, before the next part](docs/flow-1-datamine.png)

**Give feedback** on paragraphs — on the plot and on the writing style
separately — and the next part is written with it.

![Feedback: plot and writing style, carried into the next part](docs/flow-2-feedback.png)

**Fix an ending** by rewriting just one paragraph, so the next part
continues the way you want — and a planted **secret** still pays off.

![Fix the ending: replace one paragraph so the next part fits](docs/flow-3-fix-the-ending.png)

All of this is in [Advanced usage](docs/ADVANCED.md).

## The guides

| | |
|---|---|
| 📖 [**Basic usage**](docs/USAGE.md) | The video, the sketch, and the steps from an idea to a written chapter. |
| 🛠️ [**Installation**](docs/INSTALL.md) | Step by step from a bare Windows PC: drivers, Python, the model, starting the app. |
| 🧵 [**Advanced usage**](docs/ADVANCED.md) | Secrets and buildups, studying a story, rewriting single paragraphs, feedback, and the other tools behind **Enable Advanced Mode**. |

## What you need

A Windows PC with an **NVIDIA graphics card with 24 GB** of memory, an
internet connection for the one-time downloads, and about 40 GB of free
disk space. No graphics card that size? Watch [Basic usage](docs/USAGE.md)
to see what it does.
