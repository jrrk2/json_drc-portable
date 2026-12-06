#!/bin/bash
# run_vivado_timing.sh <routed.json> <routed.fasm> <synthesis.json> <top> <timing.xdc> <outdir>
# A nextpnr-himbaechel route in Vivado's timer: himbaechel2json.py, json2dcp, then tools/vivado_sta_late_rs.tcl.
# Environment: JAVA (default java), VIVADO (default vivado), TILEGRID (prjxray-db .../<device>/tilegrid.json),
# PART (default xc7vx485tffg1761-2).
set -eu
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
routed=$1; fasm=$2; syn=$3; top=$4; xdc=$(readlink -f "$5"); out=$6
JAVA=${JAVA:-java}; VIVADO=${VIVADO:-vivado}; PART=${PART:-xc7vx485tffg1761-2}
: "${TILEGRID:?set TILEGRID to prjxray-db/<family>/<device>/tilegrid.json}"
mkdir -p "$out"; out=$(readlink -f "$out")
python3 "$HERE/tools/himbaechel2json.py" "$routed" "$out/in.json" --tilegrid "$TILEGRID" --fasm "$fasm" --netlist "$syn" --top "$top" | tee "$out/himbaechel2json.log"
export RAPIDWRIGHT_PATH="$HERE/data" XRAY_WIRE_ORACLE="$HERE/oracle/$PART.oracle.txt.gz"
"$JAVA" -Xmx24g -cp "$HERE/lib/rapidwright_json2dcp.jar:$HERE/lib/rapidwright-2025.2.1-standalone-lin64.jar:$HERE/lib/gson-2.10.1.jar" \
    dev.fpga.rapidwright.json2dcp "$PART" "$out/in.json" "$out/top.dcp" > "$out/json2dcp.log" 2>&1
grep -E "^\[(split-pin|routethru|hard-sink)\]|^WARN" "$out/json2dcp.log" | cut -c1-160 | sort | uniq -c | sort -rn | head -12
cd "$out" && "$VIVADO" -mode batch -nojournal -log vivado.log -source "$HERE/tools/vivado_sta_late_rs.tcl" -tclargs top.dcp "$xdc" . > vivado.out 2>&1
grep -E "^(CLOCK|HOLD_VIOLATIONS|SETUP_VIOLATIONS|ROUTE)" vivado.out
