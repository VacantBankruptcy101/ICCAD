"""
EDA Transformation Engine
Supports: buffer insertion, gate replacement, cone optimization,
          dead gate removal, fanout balancing, logic resynthesis
"""
from __future__ import annotations
import math
from typing import Dict, List, Optional, Set, Tuple

from netlist import Netlist, Gate
from analysis import find_cone, compute_logic_depth, dangling_gates, find_gates_matching


def _fresh_name(nl: Netlist, prefix: str, extra: Optional[Set[str]] = None) -> str:
    """Generate a name that collides with no gate, net, or port."""
    existing = (set(nl.gates) | set(nl.wires) | set(nl.inputs) | set(nl.outputs)
                | nl.all_nets() | (extra or set()))
    i = 0
    while f"{prefix}{i}" in existing:
        i += 1
    return f"{prefix}{i}"


def _add_wire(nl: Netlist, net: str) -> None:
    if net not in nl.wires and net not in nl.inputs and net not in nl.outputs:
        nl.wires.append(net)


def insert_gate_before(nl: Netlist, target_gate_name: str, new_type: str,
                       extra_input: str) -> Tuple[bool, str]:
    """Replace a buf gate with a 2-input gate (original input + extra_input),
    preserving the output net and instance name."""
    g = nl.gates.get(target_gate_name)
    if not g:
        return False, f"Gate '{target_gate_name}' not found."
    if g.gate_type != 'buf':
        return False, (f"Gate '{target_gate_name}' is a {g.gate_type}, not a buf; "
                       "refusing to change its function.")
    if new_type not in ("and", "or", "nand", "nor", "xor", "xnor"):
        return False, f"'{new_type}' is not a supported 2-input gate type."
    if not g.inputs:
        return False, f"Gate '{target_gate_name}' has no inputs."
    nl.gates[target_gate_name] = Gate(name=target_gate_name, gate_type=new_type,
                                      output=g.output, inputs=[g.inputs[0], extra_input])
    return True, f"Replaced buf '{target_gate_name}' with {new_type}."


def replace_buffers_with_gate(nl: Netlist, name_pattern: str, new_type: str,
                              extra_input: str) -> Tuple[int, List[str]]:
    """Replace every buf whose name contains name_pattern with new_type."""
    replaced = []
    for g in find_gates_matching(nl, 'buf', name_pattern):
        ok, _ = insert_gate_before(nl, g.name, new_type, extra_input)
        if ok:
            replaced.append(g.name)
    return len(replaced), replaced


def remove_dangling_gates(nl: Netlist) -> Tuple[int, List[str]]:
    """Remove all gates not contributing to any primary output."""
    dangle = dangling_gates(nl)
    removed_nets = set()
    for gname in dangle:
        removed_nets.add(nl.gates.pop(gname).output)
    nl.wires = [w for w in nl.wires if w not in removed_nets]
    return len(dangle), sorted(dangle)


# ── Gate-type decomposition ──────────────────────────────────────────────────
# Each recipe builds the old function from the allowed gate types only.
# Inputs a, b (b == a for 1-input gates); output net is preserved.

def _decompose(nl: Netlist, g: Gate, allowed: Set[str],
               reserved: Set[str]) -> List[Gate]:
    a = g.inputs[0] if g.inputs else "1'b0"
    b = g.inputs[1] if len(g.inputs) > 1 else a
    out, t = g.output, g.gate_type
    gates: List[Gate] = []

    def fresh(prefix: str) -> str:
        name = _fresh_name(nl, prefix, reserved)
        reserved.add(name)
        return name

    def make(gtype: str, output: str, ins: List[str]) -> str:
        gates.append(Gate(name=fresh(f"U{gtype}_"), gate_type=gtype,
                          output=output, inputs=ins))
        _add_wire(nl, output)
        return output

    def tmp(prefix: str) -> str:
        net = fresh(prefix)
        _add_wire(nl, net)
        return net

    if t in allowed:
        return []
    # Direct equivalents
    if t == 'buf' and 'not' in allowed:
        n = tmp("n_inv_"); make('not', n, [a]); make('not', out, [n]); return gates
    if t == 'not' and 'nand' in allowed:
        make('nand', out, [a, a]); return gates
    if t == 'not' and 'nor' in allowed:
        make('nor', out, [a, a]); return gates
    if t == 'and' and {'nand', 'not'} <= allowed:
        n = tmp("n_nand_"); make('nand', n, [a, b]); make('not', out, [n]); return gates
    if t == 'or' and {'nor', 'not'} <= allowed:
        n = tmp("n_nor_"); make('nor', n, [a, b]); make('not', out, [n]); return gates
    if t == 'or' and {'nand', 'not'} <= allowed:
        na, nb = tmp("n_nota_"), tmp("n_notb_")
        make('not', na, [a]); make('not', nb, [b]); make('nand', out, [na, nb]); return gates
    if t == 'and' and {'nor', 'not'} <= allowed:
        na, nb = tmp("n_nota_"), tmp("n_notb_")
        make('not', na, [a]); make('not', nb, [b]); make('nor', out, [na, nb]); return gates
    if t == 'nand' and {'and', 'not'} <= allowed:
        n = tmp("n_and_"); make('and', n, [a, b]); make('not', out, [n]); return gates
    if t == 'nor' and {'or', 'not'} <= allowed:
        n = tmp("n_or_"); make('or', n, [a, b]); make('not', out, [n]); return gates
    if t == 'xor' and 'nand' in allowed:  # classic 4-NAND XOR
        n1 = tmp("n_x1_"); make('nand', n1, [a, b])
        n2 = tmp("n_x2_"); make('nand', n2, [a, n1])
        n3 = tmp("n_x3_"); make('nand', n3, [b, n1])
        make('nand', out, [n2, n3]); return gates
    if t == 'xnor' and {'xor', 'not'} <= allowed:
        n = tmp("n_xor_"); make('xor', n, [a, b]); make('not', out, [n]); return gates
    if t == 'xor' and {'xnor', 'not'} <= allowed:
        n = tmp("n_xnor_"); make('xnor', n, [a, b]); make('not', out, [n]); return gates
    return []


def replace_gate_type(nl: Netlist, old_type: str, new_types: List[str],
                      cone_output: Optional[str] = None) -> Tuple[int, List[str]]:
    """Replace gates of old_type with equivalent logic from new_types.
    Optionally restricted to the fanin cone of cone_output."""
    allowed = {t.lower() for t in new_types}
    scope = find_cone(nl, cone_output) if cone_output else None
    reserved: Set[str] = set()
    replaced, to_add = [], {}
    for gname, g in list(nl.gates.items()):
        if g.gate_type != old_type or (scope is not None and gname not in scope):
            continue
        new_gates = _decompose(nl, g, allowed, reserved)
        if new_gates:
            replaced.append(gname)
            for ng in new_gates:
                to_add[ng.name] = ng
    for gname in replaced:
        del nl.gates[gname]
    nl.gates.update(to_add)
    return len(replaced), replaced


# ── Fanout buffering ─────────────────────────────────────────────────────────

def insert_buffer_for_fanout(nl: Netlist, net: str, max_fanout: int) -> Tuple[int, List[str]]:
    """Insert a buffer tree on `net` so no net drives more than max_fanout
    gate inputs. Returns (buffers_inserted, new_gate_names)."""
    if max_fanout < 2:
        # A buffer tree with branching factor 1 can never reach >1 load.
        raise ValueError("max_fanout must be at least 2 to insert a buffer tree")
    consumers = nl.fanout_map().get(net, [])
    # Count input pins, not gates: a gate using net twice is two loads.
    loads = [(gname, i) for gname in consumers
             for i, inp in enumerate(nl.gates[gname].inputs) if inp == net]
    if len(loads) <= max_fanout:
        return 0, []

    inserted: List[str] = []

    def drive(source: str, pins: List[Tuple[str, int]]) -> None:
        """Drive `pins` from `source`, inserting buffers as needed so that
        `source` itself drives at most max_fanout pins."""
        if len(pins) <= max_fanout:
            for gname, idx in pins:
                g = nl.gates[gname]
                ins = list(g.inputs); ins[idx] = source
                nl.gates[gname] = Gate(g.name, g.gate_type, g.output, ins)
            return
        # Groups of at most max_fanout pins, each behind its own buffer;
        # drive_groups adds a tree level if there are too many groups for
        # `source` to drive directly.
        groups = [pins[i:i + max_fanout] for i in range(0, len(pins), max_fanout)]
        drive_groups(source, groups)

    def drive_groups(source: str, groups: List[List[Tuple[str, int]]]) -> None:
        if len(groups) <= max_fanout:
            for group in groups:
                buf_out = _fresh_name(nl, f"_fo_{net}_"); _add_wire(nl, buf_out)
                buf_name = _fresh_name(nl, "Ufo_buf_")
                nl.gates[buf_name] = Gate(buf_name, 'buf', buf_out, [source])
                inserted.append(buf_name)
                drive(buf_out, group)
            return
        # More groups than source can drive: add a level of buffers.
        per = math.ceil(len(groups) / max_fanout)
        chunks = [groups[i:i + per] for i in range(0, len(groups), per)]
        for chunk in chunks:
            buf_out = _fresh_name(nl, f"_fo_{net}_"); _add_wire(nl, buf_out)
            buf_name = _fresh_name(nl, "Ufo_buf_")
            nl.gates[buf_name] = Gate(buf_name, 'buf', buf_out, [source])
            inserted.append(buf_name)
            drive_groups(buf_out, chunk)

    drive(net, loads)
    return len(inserted), inserted


# ── Depth balancing / optimization ───────────────────────────────────────────

def balance_depth(nl: Netlist, source_net: str, targets: List[str]) -> Tuple[int, List[str]]:
    """Pad shallower target paths with buffer chains so every target has the
    same logic depth from source_net. Buffers are inserted on the target net
    itself (driver output renamed, chain drives the original net), which
    raises that target's depth by exactly the deficit."""
    depths = {t: compute_logic_depth(nl, source_net, t)[0] for t in targets}
    if not depths:
        return 0, []
    max_d = max(depths.values())
    inserted: List[str] = []
    drv = nl.driver_map()
    for t, d in depths.items():
        deficit = max_d - d
        if deficit <= 0:
            continue
        driver = drv.get(t)
        if not driver or driver in ("PI", "CONST") or driver not in nl.gates:
            continue
        g = nl.gates[driver]
        prev = _fresh_name(nl, "_bal_src_"); _add_wire(nl, prev)
        nl.gates[driver] = Gate(g.name, g.gate_type, prev, list(g.inputs))
        for i in range(deficit):
            out_net = t if i == deficit - 1 else _fresh_name(nl, "_bal_")
            _add_wire(nl, out_net)
            buf_name = _fresh_name(nl, "Ubal_")
            nl.gates[buf_name] = Gate(buf_name, 'buf', out_net, [prev])
            inserted.append(buf_name)
            prev = out_net
    return len(inserted), inserted


def replace_inv_buf_pairs(nl: Netlist) -> Tuple[int, List[str]]:
    """Replace inverter -> buffer pairs (inverter feeding only that buffer,
    and its output not a primary output) with a single inverter."""
    removed = []
    changed = True
    while changed:
        changed = False
        fo, drv = nl.fanout_map(), nl.driver_map()
        for gname, g in list(nl.gates.items()):
            if g.gate_type != 'buf' or not g.inputs:
                continue
            inp_net = g.inputs[0]
            if inp_net in nl.outputs or len(fo.get(inp_net, [])) != 1:
                continue
            drv_name = drv.get(inp_net)
            drv_gate = nl.gates.get(drv_name) if drv_name else None
            if not drv_gate or drv_gate.gate_type != 'not':
                continue
            nl.gates[drv_name] = Gate(drv_name, 'not', g.output, list(drv_gate.inputs))
            del nl.gates[gname]
            if inp_net in nl.wires:
                nl.wires.remove(inp_net)
            removed.append(gname)
            changed = True
            break
    return len(removed), removed


def optimize_cone_depth(nl: Netlist, output_net: str, max_depth: int) -> Tuple[bool, str]:
    """Reduce cone depth by rebuilding associative gate trees (AND/OR/XOR
    chains) as balanced binary trees. Old tree gates are removed."""
    current_depth, _ = compute_logic_depth(nl, to_net=output_net)
    if current_depth <= max_depth:
        return True, f"Current depth {current_depth} already satisfies max_depth={max_depth}."
    # Repeat: balancing one tree can expose another.
    for _ in range(20):
        if not _balance_one_tree(nl, output_net):
            break
        if compute_logic_depth(nl, to_net=output_net)[0] <= max_depth:
            break
    new_depth, _ = compute_logic_depth(nl, to_net=output_net)
    if new_depth <= max_depth:
        return True, f"Optimized cone depth from {current_depth} to {new_depth}."
    return False, (f"Could not reduce depth to {max_depth} (achieved {new_depth}). "
                   "Further restructuring (e.g. technology mapping) would be required.")


def _balance_one_tree(nl: Netlist, output_net: str) -> bool:
    cone = find_cone(nl, output_net)
    drv, fo = nl.driver_map(), nl.fanout_map()

    def collect(net: str, gtype: str, tree: Set[str]) -> List[str]:
        gn = drv.get(net)
        g = nl.gates.get(gn) if gn else None
        if (not g or g.gate_type != gtype or gn not in cone
                or len(fo.get(net, [])) > 1 and net != output_net):
            return [net]
        tree.add(gn)
        leaves: List[str] = []
        for inp in g.inputs:
            leaves.extend(collect(inp, gtype, tree))
        return leaves

    # Try the gate driving the output first, then other cone gates.
    ordered = sorted(cone, key=lambda n: 0 if nl.gates[n].output == output_net else 1)
    for gname in ordered:
        g = nl.gates.get(gname)
        if not g or g.gate_type not in ('and', 'or', 'xor'):
            continue
        tree: Set[str] = set()
        leaves = collect(g.output, g.gate_type, tree)
        if len(leaves) < 4:
            continue
        balanced = math.ceil(math.log2(len(leaves)))
        chain = len(tree)
        if balanced >= chain:
            continue  # already balanced enough; rebuilding gains nothing
        out_net, gtype = g.output, g.gate_type
        for old in tree:  # remove the old tree before rebuilding
            old_net = nl.gates[old].output
            del nl.gates[old]
            if old_net != out_net and old_net in nl.wires:
                nl.wires.remove(old_net)
        _rebuild_balanced_tree(nl, leaves, gtype, out_net)
        return True
    return False


def _rebuild_balanced_tree(nl: Netlist, leaves: List[str], gtype: str, final_output: str):
    current = list(leaves)
    while len(current) > 1:
        nxt = []
        for i in range(0, len(current) - 1, 2):
            a, b = current[i], current[i + 1]
            is_last = (len(current) == 2)
            out_net = final_output if is_last else _fresh_name(nl, "_btree_")
            _add_wire(nl, out_net)
            gname = _fresh_name(nl, "Ubtree_")
            nl.gates[gname] = Gate(gname, gtype, out_net, [a, b])
            nxt.append(out_net)
        if len(current) % 2 == 1:
            nxt.append(current[-1])
        current = nxt
