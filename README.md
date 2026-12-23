# ICCAD 2026 Contest Problem A — cada0001_alpha

An LLM-assisted gate-level Verilog netlist exploration and transformation
engine, by Daniel Fowler. It accepts natural-language requests on stdin,
interprets them (local heuristics first, LLM only as a fallback), and
executes EDA operations on a loaded netlist.

## Quick start (no API key needed)

```bash
git clone https://github.com/VacantBankruptcy101/ICCAD.git
cd ICCAD
python3 -m venv .venv && source .venv/bin/activate   # optional but recommended
pip install -r requirements.txt
python3 cada0001_alpha.py < examples/requests.txt
```

That runs a full session against `examples/sample.v`: load the design,
report logic depth, check paths, find and replace buffers, remove dangling
gates, report clock domains, and write the modified netlist to
`examples/sample_out.v`. Responses are printed in `#RESPONSE N` / `#END N`
format and mirrored to the testcase log (`sample1.log`).

Interactive use works too — type one request per line, Ctrl-D to finish:

```bash
python3 cada0001_alpha.py
Please read design from examples/sample.v
What is the maximum logic depth?
```

## Optional: LLM fallback for novel phrasings

Common request patterns are handled locally by regex heuristics with no
API call. For anything else, configure an LLM provider:

```bash
cp config.example.yaml config.yaml     # config.yaml is git-ignored
export OPENAI_API_KEY=...              # or ANTHROPIC_API_KEY=...
python3 cada0001_alpha.py -config config.yaml
```

**Never commit an API key.** Keys are read from the environment variables
above; `config.yaml` only selects the provider and model.

## Example requests

- `Please read design from path/to/design.v`
- `What is the maximum logic depth?` / `... from input a to output y?`
- `Is there a path from a to y?` / `Does every path from a to y pass through n2?`
- `How many gates are in the cone of y?`
- `Which outputs have a cone with more than 100 gates?`
- `Find buffers whose name includes gc`
- `Replace the found buffers with an AND gate and connect the other input to en`
- `Remove dangling gates`
- `Report the clock domains`
- `Write the design to path/to/out.v`

## Architecture

```
stdin ──► ContestSystem ──► local heuristics ──┐
                    │                           ▼
                    └──► EDAAgent ──► LLM API ──► ToolDispatcher ──► EDA engine
```

| File | Purpose |
|---|---|
| `cada0001_alpha.py` | Main loop, stdin/stdout, log management, heuristic interpreter |
| `cada0001_alpha` | Shell wrapper entry point (`./cada0001_alpha [-config config.yaml]`) |
| `agent.py` | LLM API client (OpenAI/Anthropic, stdlib urllib) + tool-spec prompt |
| `dispatcher.py` | Maps tool-call dicts to EDA operations, formats responses |
| `netlist.py` | Verilog parser (ANSI + non-ANSI ports, primitives, DFFs, buses, constants, comments, simple `assign`), netlist model, Verilog writer |
| `analysis.py` | Path queries, logic depth, fanin cones, clock domains |
| `transform.py` | Buffer/gate replacement, fanout buffer trees, depth balancing and cone optimization, dead-gate removal, gate-type decomposition |
| `examples/` | Sample netlist and a scripted request session |
| `tests/` | Regression tests (`python3 -m unittest discover -s tests -v`) |

## Design decisions

1. **Heuristics first.** Common contest patterns are matched locally, giving
   sub-second responses with no API latency or key required. The LLM only
   interprets phrasings the rules do not cover, and it can only select from
   the same bounded set of dispatcher operations — it cannot invent a
   transformation.
2. **Stateful follow-ups.** The system remembers the last gate search, so
   "replace the found buffers with..." resolves in context. State resets at
   each new testcase.
3. **DFF-aware analysis.** Flip-flops are combinational cut points; paths
   and cones do not cross them, matching timing-analysis semantics.

## Supported operations

Analysis: maximum logic depth (globally or between nets), combinational
path existence (with exclusion), every-path-through queries, fanin-cone
gate counts, large-cone reporting, clock domains / same-clock checks, gate
search by type and name pattern, design statistics.

Transformations: replace pattern-matched buffers with a 2-input gate,
remove dangling gates, insert fanout buffer trees, balance path depths,
replace a gate type with equivalent logic from an allowed set (e.g.
OR → NAND+NOT), collapse inverter→buffer pairs, and optimize a cone's
depth by rebuilding associative gate trees as balanced trees.

## Dependencies

- Python 3.8+
- `networkx`, `pyyaml` (see `requirements.txt`)
- Standard library only for LLM API calls

## Research paper

`research-paper.md` documents the project's design and key findings in
APA 7th edition format.
