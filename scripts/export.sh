#!/usr/bin/env bash
# For every KiCad project in the repo, export schematic PDF, layout PDF, 3D STEP,
# 3D renders and the JLCPCB fabrication files (Gerber zip, BOM CSV, placement CSV)
# into the exports/ folder next to that project.
# Used by .github/workflows/export.yml; also runs locally:
#   scripts/export.sh
#   KICAD_CLI="flatpak run --filesystem=$PWD --command=kicad-cli org.kicad.KiCad" \
#   KICAD_PYTHON="flatpak run --filesystem=$PWD --command=python3 org.kicad.KiCad" scripts/export.sh
set -euo pipefail
cd "$(dirname "$0")/.."

KICAD_CLI=${KICAD_CLI:-kicad-cli}
KICAD_PYTHON=${KICAD_PYTHON:-python3}

# temporary files of the project being exported
ONBOARD= FAB=
cleanup() {
  if [ -n "$ONBOARD" ]; then
    rm -rf "$ONBOARD.kicad_pcb" "$ONBOARD.kicad_prl" "$ONBOARD.kicad_pro" "$FAB"
  fi
}
trap cleanup EXIT

export_project() {
  local dir name sch pcb out inner layers side
  dir=$(dirname "$1")
  name=$(basename "$1" .kicad_pro)
  sch=$dir/$name.kicad_sch
  pcb=$dir/$name.kicad_pcb
  out=$dir/exports
  # temporary board next to the real one so ${KIPRJMOD} model paths still resolve
  ONBOARD=$dir/_ci_onboard
  FAB=$out/_fab_tmp
  mkdir -p "$out"

  echo "=== $name ($dir)"

  echo "== Schematic PDF (root sheet + all sub-sheets)"
  $KICAD_CLI sch export pdf "$sch" --output "$out/${name}_schematic.pdf"

  # inner copper layers of this board, empty on a 2-layer board
  inner=$(grep -oE '^[[:space:]]*\([0-9]+ "In[0-9]+\.Cu"' "$pcb" | grep -oE 'In[0-9]+\.Cu' | tr '\n' ',' || true)
  layers="F.Cu,${inner}B.Cu"

  echo "== Layout PDF (one page per layer)"
  $KICAD_CLI pcb export pdf "$pcb" --output "$out/${name}_layout.pdf" \
    --mode-multipage \
    --layers "F.SilkS,$layers,B.SilkS,F.Fab,B.Fab" \
    --common-layers Edge.Cuts \
    --include-border-title

  echo "== Board copy without the parts parked outside the outline"
  $KICAD_PYTHON scripts/onboard_board.py "$pcb" "$ONBOARD.kicad_pcb"
  cp "$1" "$ONBOARD.kicad_pro"

  echo "== 3D STEP"
  $KICAD_CLI pcb export step "$ONBOARD.kicad_pcb" --output "$out/$name.step" --force --subst-models

  echo "== 3D renders"
  for side in top bottom; do
    $KICAD_CLI pcb render "$ONBOARD.kicad_pcb" --output "$out/${name}_3d_${side}.png" \
      --side "$side" --rotate '-35,0,25' --perspective --quality high \
      --background opaque --width 1600 --height 1000
  done

  # never produce orderable files for a board that is not completely routed
  mkdir -p "$FAB"
  $KICAD_CLI pcb drc "$pcb" --format json --severity-error --refill-zones --output "$FAB/drc.json"
  if ! $KICAD_PYTHON -c 'import json,sys; sys.exit(bool(json.load(open(sys.argv[1], encoding="utf-8"))["unconnected_items"]))' "$FAB/drc.json"; then
    echo "== $name is not fully routed: no JLCPCB fabrication files"
    rm -f "$out/${name}_gerbers.zip" "$out/${name}_bom.csv" "$out/${name}_cpl.csv"
    cleanup
    return
  fi

  echo "== JLCPCB fabrication files"
  rm -rf "$FAB"; mkdir -p "$FAB/gerbers"
  # JLC's KiCad settings: Protel extensions, no X2 attributes, no netlist,
  # separate PTH/NPTH Excellon drill files in mm
  $KICAD_CLI pcb export gerbers "$pcb" --output "$FAB/gerbers/" \
    --layers "$layers,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts" \
    --no-x2 --no-netlist --subtract-soldermask --check-zones
  $KICAD_CLI pcb export drill "$pcb" --output "$FAB/gerbers/" \
    --format excellon --excellon-units mm --excellon-zeros-format decimal \
    --excellon-oval-format alternate --excellon-separate-th \
    --generate-map --map-format gerberx2
  $KICAD_CLI pcb export pos "$pcb" --output "$FAB/pos.csv" \
    --format csv --units mm --side both --exclude-dnp
  $KICAD_CLI sch export bom "$sch" --output "$FAB/bom.csv" \
    --fields 'Value,Reference,Footprint,LCSC,${QUANTITY}' \
    --labels 'Comment,Designator,Footprint,LCSC Part #,Quantity' \
    --group-by 'Value,Footprint,LCSC' --ref-range-delimiter '' --exclude-dnp
  $KICAD_PYTHON scripts/jlc_package.py "$FAB" "$out" "$name"

  cleanup
  ls -la "$out"
}

found=0
while IFS= read -r pro; do
  export_project "$pro"
  found=1
done < <(find . -name '*.kicad_pro' -not -path '*-backups/*' -not -path '*/.history/*' -not -name '_ci_*' | sort)

[ "$found" = 1 ] || { echo "No KiCad project found" >&2; exit 1; }
