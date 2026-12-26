# Kit Prisme NEW

Robotics teaching kit from Robopoly, meant to replace the current Prisme kit. It is a stack of small boards, described in [docs/design.md](docs/design.md) with [cost estimates](docs/costs.md).

**Draft: the boards are placed but not routed, and nothing has been built or tested.**

## The three kits

| A: power, compute, light | B: power, compute, sense, drive | C: power, compute, arm |
|---|---|---|
| ![Kit A](docs/renders/kit_A.png) | ![Kit B](docs/renders/kit_B.png) | ![Kit C](docs/renders/kit_C.png) |

## Boards

Open a board with KiCad 10.

| Folder | Board |
|---|---|
| [power](power) | charger, battery protection, 5 V and 3V3 |
| [compute](compute) | ESP32-S3 |
| [sense](sense) | IR proximity sensors |
| [line](line) | floor sensors |
| [drive](drive) | base with battery holder and motors |
| [servo](servo) | robot arm |
| [light](light) | RGB LEDs |

## Exports

The [export workflow](.github/workflows/export.yml) writes PDFs, STEP and renders to `<board>/exports/` on every push to `main` that changes the design. JLCPCB fabrication files are only produced for a fully routed board.

To run the same export locally: `scripts/export.sh` (needs KiCad 10, see the comment at the top of the script).

## Layout of the repo

| Path | Content |
|---|---|
| `power/`, `compute/`, ... | one KiCad project per board |
| `lib/` | libraries shared by the boards |
| `scripts/` | export and render scripts |
| `docs/` | documentation, renders and logo |

The first single-board prototype is in the git history (commit `7c48c02`).
