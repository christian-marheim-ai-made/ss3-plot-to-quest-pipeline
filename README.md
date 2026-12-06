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
