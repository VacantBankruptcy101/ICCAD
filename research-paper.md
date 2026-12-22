# Heuristics First, Language Model Second: A Hybrid System for LLM-Assisted Netlist Exploration and Transformation

Daniel Fowler

December 22, 2026

## Abstract

This paper documents the key findings from an analysis of a submission to Problem A of the 2026 CAD Contest at ICCAD, "LLM-Assisted Netlist Exploration and Transformation" (Fowler, 2026). The system, cada0001_alpha, accepts natural-language requests about a gate-level Verilog netlist and executes electronic design automation (EDA) operations in response. Its central design finding is architectural: rather than sending every request to a large language model (LLM), the system first attempts local regex-based heuristic interpretation, which the project documentation estimates covers approximately 90% of contest request patterns, and reserves the LLM, configurable between OpenAI and Anthropic models, as a fallback for novel phrasings. Behind that interface sits a deterministic EDA engine of roughly 2,100 lines of Python across six modules, exposing 18 dispatched operations spanning path and depth analysis, fanin-cone and clock-domain queries, and transformations including buffer insertion, dangling-gate removal, gate-type replacement, and cone-depth optimization. Flip-flops are treated as combinational cut points, matching timing-analysis semantics. The repository contains no tests, benchmarks, or contest results, so performance and correctness claims remain unverified, and the committed configuration file contains API credentials that should be rotated and removed. The project nevertheless demonstrates a reusable pattern for LLM-assisted EDA: deterministic tools do the engineering, and the language model only interprets what rules cannot.

*Keywords:* electronic design automation, gate-level netlist, hybrid systems, ICCAD CAD Contest, large language models, Verilog

## Heuristics First, Language Model Second: A Hybrid System for LLM-Assisted Netlist Exploration and Transformation

Problem A of the 2026 CAD Contest at the International Conference on Computer-Aided Design (ICCAD), sponsored by Cadence Design Systems, asked contestants to build a system that explores and transforms gate-level netlists under natural-language instruction (ICCAD CAD Contest, 2026). The task sits at an awkward boundary. Netlist operations such as logic-depth computation, path queries, and buffer insertion are exact graph algorithms with right and wrong answers, while the requests describing them arrive as free-form English with unpredictable phrasing. A system that sends every request to a large language model (LLM) inherits the model's latency, cost, and nondeterminism for operations that need none of them; a system built only on pattern matching breaks on the first unanticipated sentence. The submission analyzed here, cada0001_alpha (Fowler, 2026), resolves that tension with a hybrid architecture, and that resolution is its principal finding.

## Method

The project repository was examined as committed on June 15, 2026, comprising six Python modules totaling approximately 2,100 lines, a configuration file, and project documentation. The main loop (cada0001_alpha.py) reads requests from standard input, one per line, and emits responses in the contest's required #RESPONSE / #END format, mirrored to a per-testcase log file. Each request passes through three interpretation layers. First, testcase boundaries and design read/write commands are detected locally. Second, a local heuristic interpreter applies regular-expression rules for common request patterns, including maximum logic depth, path existence with optional exclusion, every-path-through queries, clock-domain questions, cone gate counts, gate search by type and name pattern, buffer replacement, dangling-gate removal, fanout buffering, depth optimization, and gate-type replacement. Third, requests that no rule matches are sent to an LLM agent (agent.py), which prompts a configurable model, OpenAI's gpt-4o-mini or Anthropic's claude-haiku-4-5 at temperature 0.2, to return a structured tool call. Both paths converge on a tool dispatcher (dispatcher.py) that maps tool-call dictionaries to operations in the EDA engine and formats the responses, so heuristic and LLM interpretations execute identical code.

The engine itself is layered. A netlist module parses gate-level Verilog, including primitives, flip-flops, buses, constants, and comments, into a graph representation built on NetworkX, and writes transformed netlists back to Verilog. An analysis module implements fanin-cone extraction, logic-depth computation with path reconstruction, path-existence and every-path-through queries, clock-domain grouping, large-cone reporting, and gate search. A transformation module implements buffer replacement with two-input gates, dangling-gate removal, gate-type decomposition into allowed gate sets (for example, OR rebuilt from NAND and NOT), buffer-tree insertion for high-fanout nets, path-depth balancing, inverter-buffer pair elimination, and cone-depth optimization through balanced-tree restructuring. Throughout, D-type flip-flops act as combinational cut points, so paths are not traced through sequential elements.

## Results

Table 1 summarizes the system's components. Three findings stand out. First, the interpretation layer is deliberately asymmetric: the documentation estimates that local heuristics handle approximately 90% of contest patterns with sub-second response and no API dependency, while the LLM is invoked only for novel phrasings. The contest's repetitive, template-like request stream makes this the right default, because the common case becomes deterministic, free, and fast, and model risk is confined to the long tail. Second, the system is stateful across requests. It remembers the gate type and name pattern from the most recent gate search, so a follow-up such as "replace the found buffers" resolves against conversational context, and it resets that state, along with the LLM conversation, at each testcase boundary while opening the testcase's log file. Third, the operation surface is broad and symmetric: 18 dispatched tools divide between analysis queries (depth, paths, cones, clock domains, gate search, design statistics, condition verification) and transformations (buffer and gate replacement, dead-logic removal, fanout buffering, depth balancing and optimization), with design read/write completing the loop from Verilog input to transformed Verilog output.

**Table 1**

*Components of the cada0001_alpha System and Their Roles*

| Component | Role | Key finding |
| --- | --- | --- |
| Main loop and heuristic interpreter | Stdin/stdout protocol, regex interpretation | Estimated 90% of patterns handled without an LLM call |
| LLM agent | Fallback interpretation via structured tool calls | Provider-configurable; temperature 0.2 for determinism |
| Tool dispatcher | Maps tool calls to engine operations | 18 operations; one execution path for both interpreters |
| Netlist module | Verilog parser, graph model, Verilog writer | Handles primitives, flip-flops, buses, constants |
| Analysis module | Depth, paths, cones, clock domains | Flip-flops treated as combinational cut points |
| Transformation module | Buffering, decomposition, optimization | Includes balanced-tree cone-depth optimization |

Equally important is what the repository does not contain. There are no tests, no benchmark netlists, no recorded contest scores, and no evaluation of interpretation accuracy, so the 90% heuristic-coverage figure and the correctness of the transformation operations are design assertions rather than measured results. The documentation also describes a package layout, a cada0001 directory with a shell-wrapper entry point, that does not match the committed flat file layout, in which no wrapper exists, so the documented invocation would not run as written from a fresh checkout. Finally, the committed configuration file contains live-format API credentials for both providers. Credentials in version control must be treated as compromised; they should be revoked and rotated, removed from the repository history, and supplied through environment variables, which the agent code already supports as a fallback.

## Discussion

The hybrid pattern generalizes beyond this contest. LLM-assisted engineering tools fail in two characteristic ways: the model is trusted with computation it should not perform, or rigid parsers shatter on linguistic variation. Cada0001_alpha avoids both by assigning each layer the work it is good at. Rules handle the predictable majority deterministically. The model handles linguistic novelty, but only as an interpreter producing a structured tool call, never as the executor; every operation it can request is a bounded, deterministic function in the dispatcher, so a misinterpretation can select the wrong operation but cannot invent an invalid transformation. Stateful follow-up handling and testcase-scoped logging show the same pragmatism applied to the contest protocol itself.

The gaps are the natural next steps. A regression suite over sample netlists, with expected depths, path answers, and post-transformation equivalence checks, would convert the coverage and correctness assertions into measurements; the analysis module already contains a simple cone-signature equivalence check that such a suite could build on. Reconciling the documentation with the committed layout, and adding the missing entry-point wrapper, would make the submission reproducible from a fresh clone. Removing the committed credentials and rotating the exposed keys is urgent regardless of any further development. With those additions, the repository would document not only a sound architecture but evidence that it works.

## Conclusion

Cada0001_alpha's key finding is that LLM-assisted netlist exploration does not require an LLM in the loop for most requests. A heuristic-first interpreter with an LLM fallback, converging on a single deterministic dispatcher over a layered analysis and transformation engine, delivers speed and reproducibility for common patterns while retaining flexibility for novel ones, and treats sequential elements with correct timing semantics throughout. The absence of tests and results, the documentation-layout mismatch, and the committed API credentials are the project's principal weaknesses. Addressed, they would leave a compact, reusable template for hybrid natural-language interfaces to exact engineering tools.

## References

Fowler, D. (2026). *ICCAD* [Computer software]. GitHub. https://github.com/VacantBankruptcy101/ICCAD

ICCAD CAD Contest. (2026). *2026 CAD Contest @ ICCAD*. https://www.iccad-contest.org/
