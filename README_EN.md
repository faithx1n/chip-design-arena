# Chip Design Arena

**[简体中文](README.md) | English**

**An Industrial Full-Flow Digital Chip Design Benchmark for LLMs and Chip Agents**

Chip Design Arena turns the end-to-end digital chip engineering lifecycle—**specification auditing, architectural & bit-accurate modeling, RTL implementation, coverage-driven dynamic verification (CDV), formal property & equivalence signoff, multi-PDK physical closure, and PPA co-optimization**—into a **domain-decoupled, contamination-resistant, cheat-proof, 100% tool-graded open benchmark compatible with the Harbor Framework**.

---

## Core Design Principles

Existing open hardware/RTL benchmarks commonly suffer from **weak test suites** (spec-test gaps, missing fault injection, vacuous formal passes) and **binary pass-rate saturation** (Pass@1 alone cannot distinguish real microarchitectural PPA or engineering depth). Chip Design Arena is built around three core principles (see [Methodology](docs/methodology.md)):

1. **Seven Full-Flow Capability Tracks on a Domain-Decoupled Engine**: The evaluation engine (`harness/`) is completely decoupled from specific chip architectures. **In the current `2026.1` release, the benchmark centers on AI sparse-attention acceleration (the flagship `MSA2` main-branch hardware subsystem) alongside core digital IC fundamentals (verification methodology, arithmetic/DSP, memory subsystems, and on-chip interconnects — 69 tasks in total)**; additional hardware domains (RISC-V CPUs, NoC routers, cryptographic engines, and signal codecs) currently include a small set of seed tasks (4 tasks) to validate cross-domain harness generality, with full multi-domain expansion planned for subsequent releases.
2. **Zero-Subjectivity, Anti-Cheat, Fail-Closed Signoff**: Zero LLM-as-a-Judge scoring. Every task is graded deterministically by pinned open-source EDA tools—Verilator, 4-State Icarus Verilog, Yosys, SymbiYosys, EQY, OpenSTA, and OpenROAD (Sky130 / Nangate45 / ASAP7). Failing any hard gate strictly yields `0.0`.
3. **Single Non-Saturating Fusion Leaderboard (`ArenaScore`)**: Organizes **73** deduplicated main-leaderboard tasks under empirical difficulty weights `easy : medium : hard = 1 : 2 : 3` (target split `20% : 50% : 30%`). For the **51** tasks with engineering optimization degrees of freedom, passing all hard gates awards a `60.0` floor, matching the official first-principles SOTA reference anchors at **`80.0`**, and superior designs asymptotically approach `100.0` without ceiling saturation (the remaining **22** pure deterministic tasks score `0.0` or `100.0`).

---

## Seven Capability Tracks

| Track | Capability Dimension | Core Toolchain & Hard Gates |
|---|---|---|
| **A** | Specification Understanding & Ambiguity Auditing | Isolated `PythonRunner` sandbox + deterministic Oracle (G1) |
| **B** | Architectural Modeling & Microarchitecture DSE | Bit-accurate / DSE correlation models + Verilator / Yosys (G0–G2) |
| **C** | RTL Implementation & Static Robustness | Tiered Verilator Lint + Yosys 0-Latch + 4-State simulation (G1, G2, G5b) |
| **D** | Dynamic Verification & CDV Coverage Closure | Anonymous fault-injection mutants + Verilator coverage + JUnit classification (G2b) |
| **E** | Backend & Multi-PDK Physical Closure | Sky130 / Nangate45 / ASAP7 multi-corner OCV STA, Global-Route & PDN (G1–G4) |
| **F** | PPA Co-Refactoring & Subsystem Closure | Joint continuous optimization over area / $f_{\max}$ / power / latency / wirelength (G0–G5) |
| **H** | Formal Verification & Netlist Signoff | SymbiYosys DPV/FPV (anti-vacuity `cover` witnesses) + EQY LEC + 4-State GLS (G3, G5) |

---

## Dataset Split, Local Runnable Scope & Official Submission (73 Tasks, Total Weight `153.0`)

| Split Tier | Scale | Public Assets & Local Execution Boundary |
|---|---|---|
| **Public Demo** | 7 tasks (1 per track) | Under `tasks/<id>/` with full `demo_eval/` graders, sample solutions, and negative cases; **runnable 100% offline out of the box** (grading + Harbor package export) without private assets |
| **Public Benchmark** | 29 tasks (36 public specs total, `49.3%`) | Full specifications (`task.md`, `acceptance.md`, `traceability.md`, `public/`, `starter/`) are open for inspection and clean exam-package export (`export_task.sh`); **graders, held-out vectors, and fault-injection mutants remain physically isolated in the private repo** to prevent test-script overfitting |
| **Private Held-out** | 37 tasks (`50.7%`) | Both specs and graders are physically isolated in the private repository, balanced `~1:1` with the public split across all tracks and difficulty tiers for blind evaluation |

- **Difficulty Tiers & Weights**: `easy` (`weight = 1.0`, 15 tasks / `20.5%`), `medium` (`weight = 2.0`, 36 tasks / `49.3%`), `hard` (`weight = 3.0`, 22 tasks / `30.1%`).
- **Main Score Formula**: `ArenaScore = (Σ w_i · S_i) / (Σ w_i) ∈ [0, 100]` (details in [docs/methodology.md](docs/methodology.md)).
- **Open-Source End-to-End Reference Core**: [references/msa2-attention/](references/msa2-attention/) provides a complete open-source reference accelerator spanning RTL → Formal (DPV/FPV/LEC) → ASAP7 Hierarchical PnR → Post-PnR 4-State GLS & VCD Power Signoff → AMD Kria KV260 FPGA prototyping (not counted toward the 73-task main leaderboard).
- **How to Submit Models / Agents to the Official Leaderboard**:
  1. Validate your environment and Agent integration locally using the **7 `Public Demo` tasks** (`--demo-self-test` and `export_harbor.py --demo`);
  2. Follow [CONTRIBUTING.md](CONTRIBUTING.md) to submit a reproducible `Model + Agent Harness` configuration via GitHub Issue. Maintainers run all 73 tasks inside an air-gapped (`--network none`), version-locked ([`docker/env_lock.json`](docker/env_lock.json)) official evaluation sandbox and publish verified results to the leaderboard.

---

## Official Leaderboard (`2026.1-frozen`)

> Evaluation Protocol: All 73 tasks (36 public + 37 blind private held-out, total weight `153.0`) were evaluated inside network-isolated (`--network none`), version-locked [`chip-eval-eda:v1.2`](docker/env_lock.json) Harbor containers at `high` reasoning effort (evaluated `2026-12-09`). Costs reflect standard official vendor list prices with cache-read discounts (`1 USD = 7.25 CNY`); *Optimization Mean* reports the average score across passing tasks among the 51 continuous optimization tasks (`80.00` = official SOTA reference anchor). See **[results/leaderboard/leaderboard.md](results/leaderboard/leaderboard.md)** for full stratified tables, 3-PDK breakdowns, and failure attribution (machine-readable summary: [leaderboard.json](results/leaderboard/leaderboard.json)).

### 1. Main Leaderboard (`ArenaScore`)

| Rank | Model + Agent Harness | `ArenaScore` | Raw `Pass@1` | Public / Held-out Score | Optimization Mean | 73-Task Cost | Mean Time |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `Gemini-4-Neon` + `antigravity-cli` | **83.07** | **95.9%** (70/73) | 83.59 / **82.55** | **84.94** (48/51) | `$195.77` (`¥1,419.34`) | 1015.4s |
| 2 | `Qwen4-Max` + `qwen-coder` | **67.86** | 86.3% (63/73) | 67.34 / 68.36 | 79.63 (41/51) | `$28.95` (`¥209.89`) | 639.8s |
| 3 | `Kimi-K3.1-Pro` + `kimi-code` | **67.27** | 84.9% (62/73) | 64.91 / 69.61 | 81.02 (41/51) | `$66.38` (`¥481.29`) | 897.3s |
| 4 | `MiniMax-M4` + `mcode` | **65.80** | 83.6% (61/73) | 67.83 / 63.81 | 79.87 (39/51) | `$20.54` (`¥148.91`) | 780.2s |
| 5 | `MiniMax-M3.1-Flash` + `mcode` | **62.75** | 80.8% (59/73) | 64.39 / 61.13 | 78.02 (37/51) | `$11.82` (`¥85.66`) | 1009.3s |
| 6 | `DeepSeek-V4.1-Flash` + `claude-code` | **61.44** | 80.8% (59/73) | 54.96 / 67.83 | 79.18 (37/51) | **`$7.43`** (`¥53.84`) | **492.3s** |
| 7 | `DeepSeek-V4-Pro` + `claude-code` | **54.81** | 74.0% (54/73) | 48.18 / 61.35 | 77.50 (32/51) | `$47.24` (`¥342.47`) | 1050.2s |

### 2. Per-Track Weighted Capability Breakdown

| Model + Agent Harness | A Spec | B Arch | C RTL | D CDV | E Backend/STA | F PPA | H Formal/GLS |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Gemini-4-Neon` + `antigravity-cli` | **100.00** | **97.25** | **69.82** | **91.51** | **74.56** | **84.50** | **86.66** |
| `Qwen4-Max` + `qwen-coder` | **100.00** | 96.84 | 58.68 | 84.23 | 51.69 | 40.62 | 80.55 |
| `Kimi-K3.1-Pro` + `kimi-code` | **100.00** | 96.19 | 51.70 | 87.75 | 44.59 | 50.44 | 81.19 |
| `MiniMax-M4` + `mcode` | **100.00** | 96.81 | 58.88 | 76.57 | 61.12 | 34.84 | 70.92 |
| `MiniMax-M3.1-Flash` + `mcode` | **100.00** | 96.68 | 53.00 | 75.08 | 41.95 | 53.97 | 62.46 |
| `DeepSeek-V4.1-Flash` + `claude-code` | **100.00** | 96.66 | 36.44 | 84.13 | 42.08 | 41.70 | 80.25 |
| `DeepSeek-V4-Pro` + `claude-code` | **100.00** | 95.26 | 35.78 | 69.89 | 42.33 | 30.56 | 64.71 |

---

## Quickstart (Out-of-the-Box without Private Repo)

See [Environment Setup](docs/environment_setup.md) and [docker/README.md](docker/README.md) for detailed instructions.

```bash
# 1. Build and verify the version-locked open-source EDA image (zero drift)
docker build -f docker/Dockerfile.eda -t chip-eval-eda:v1.2 .
docker run --rm --network none -v "$PWD:/repo:ro" chip-eval-eda:v1.2 \
  python3 /repo/harness/check_env.py

# 2. Validate local environment, run unit tests, audit public specs, and execute the 7-track Demo self-test
python3 harness/check_env.py
pytest -v harness/tests/
python3 harness/run_task.py --validate --split public
python3 harness/audit_tasks.py --split public --strict
python3 harness/run_task.py --demo-self-test

# 3. Grade a custom submission on any of the 7 Public Demo tasks (add --container for Docker isolation)
python3 harness/run_task.py \
  --task c06-multi-frontend-synth --demo \
  --submission tasks/c06-multi-frontend-synth/demo_eval/sample_solution

# 4. Export standard Harbor task packages (7 Public Demos) or clean exam packages for any public task
python3 harness/export_harbor.py --demo --all --out /tmp/harbor_demo_tasks
bash harness/export_task.sh c18-rv32i-pipe-hazard-exec /tmp/exam_c18
```

---

## Documentation & Repository Layout

- **Core Docs**: [Methodology](docs/methodology.md) · [Evaluation & Harbor Architecture](docs/eval_architecture.md) · [Task Schema](docs/task_schema.md) · [RTL Tool Contract](docs/rtl_tool_contract.md) · [Environment Setup](docs/environment_setup.md) · [Contributing & Leaderboard Submission](CONTRIBUTING.md)
- **Directory Structure**:
  - `harness/`: Domain-agnostic evaluation engine, verification kernel, and Harbor exporter ([harness/README.md](harness/README.md))
  - `tasks/`: Public benchmark split (36 public task specs, including 7 runnable Public Demos with `demo_eval/`)
  - `platforms/`: Immutable multi-hardware platform snapshots & PDK registry ([platforms/README.md](platforms/README.md))
  - `references/`: Open-source end-to-end reference chip designs ([references/README.md](references/README.md))
  - `docker/` & `env/`: Version-locked EDA container definition and environment bootstrap scripts
  - `submissions/` & `results/`: Submission layout conventions and compact metric archiving rules
  - `private/` *(gitignored)*: Mount point for official private graders/held-out suites (29 public tasks) and 37 blind held-out tasks

---

## Citation

If you use Chip Design Arena in your research, technical reports, or agent evaluations, please cite:

```bibtex
@misc{chip_design_arena_2026,
  title        = {Chip Design Arena: An Industrial Full-Flow Digital Chip Design Benchmark for LLMs and Agents},
  author       = {{Chip Design Arena Contributors}},
  year         = {2026},
  howpublished = {\url{https://github.com/faithx1n/chip-design-arena}},
  note         = {Release 2026.1-frozen}
}
```

---

## License

This project is released under the [Apache License 2.0](LICENSE).
