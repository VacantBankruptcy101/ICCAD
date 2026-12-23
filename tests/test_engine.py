"""Regression tests for the cada0001_alpha EDA engine.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from netlist import parse_verilog, write_verilog
import analysis as ana
import transform as tr
from dispatcher import ToolDispatcher
from cada0001_alpha import ContestSystem

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "examples", "sample.v")


def load_sample():
    with open(SAMPLE) as f:
        return parse_verilog(f.read())


class TestParser(unittest.TestCase):
    def test_non_ansi_sample(self):
        nl = load_sample()
        self.assertEqual(nl.module_name, "sample")
        self.assertIn("a", nl.inputs)
        self.assertEqual(sorted(nl.outputs), ["y", "z"])
        self.assertTrue(nl.gates["ff1"].is_dff())

    def test_ansi_ports_and_unnamed_gate(self):
        nl = parse_verilog("module m(input a, b, output y); and (y, a, b); endmodule")
        self.assertEqual(nl.inputs, ["a", "b"])
        self.assertEqual(nl.outputs, ["y"])
        self.assertEqual(len(nl.gates), 1)

    def test_assign_and_positional_dff(self):
        nl = parse_verilog(
            "module m; input clk, d; output y, q; assign y = d;"
            " dff ff1 (q, d, clk, 1'b1); endmodule")
        self.assertEqual(nl.gates["ff1"].output, "q")
        self.assertEqual(nl.gates["ff1"].inputs[0], "clk")

    def test_write_roundtrip(self):
        nl = load_sample()
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "out.v")
            write_verilog(nl, path)
            with open(path) as f:
                nl2 = parse_verilog(f.read())
        self.assertEqual(len(nl2.gates), len(nl.gates))
        self.assertEqual(sorted(nl2.outputs), ["y", "z"])


class TestAnalysis(unittest.TestCase):
    def test_depth_and_paths(self):
        nl = load_sample()
        depth, _ = ana.compute_logic_depth(nl, to_net="y")
        self.assertEqual(depth, 5)
        self.assertTrue(ana.path_exists(nl, "a", "y")[0])
        self.assertFalse(ana.path_exists(nl, "y", "a")[0])
        self.assertTrue(ana.every_path_passes_through(nl, "a", "y", "n2")[0])
        # Depth measured from a specific net is relative to it.
        self.assertEqual(ana.compute_logic_depth(nl, "n2", "y")[0], 3)

    def test_cone_stops_at_dff(self):
        nl = load_sample()
        cone = ana.find_cone(nl, "z")
        self.assertIn("ff1", cone)
        self.assertNotIn("g1", cone)  # behind the flip-flop cut point

    def test_clock_domains(self):
        nl = load_sample()
        self.assertEqual(ana.get_clock_domains(nl), {"clk": ["ff1"]})


class TestTransform(unittest.TestCase):
    def test_replace_buffers(self):
        nl = load_sample()
        count, _ = tr.replace_buffers_with_gate(nl, "gc", "and", "en")
        self.assertEqual(count, 1)
        self.assertEqual(nl.gates["gc_buf1"].gate_type, "and")
        self.assertEqual(nl.gates["gc_buf1"].inputs, ["n2", "en"])

    def test_remove_dangling(self):
        nl = load_sample()
        count, names = tr.remove_dangling_gates(nl)
        self.assertEqual(names, ["g_dead"])

    def test_or_to_nand_not(self):
        nl = parse_verilog("module m; input a, b; output y; or g1 (y, a, b); endmodule")
        count, _ = tr.replace_gate_type(nl, "or", ["nand", "not"])
        self.assertEqual(count, 1)
        types = sorted(g.gate_type for g in nl.gates.values())
        self.assertEqual(types, ["nand", "not", "not"])  # no gate lost to a name clash
        drivers = [g for g in nl.gates.values() if g.output == "y"]
        self.assertEqual(len(drivers), 1)

    def test_fanout_tree_respects_limit(self):
        n = 100
        src = ("module m; input a; output " + ", ".join(f"y{i}" for i in range(n)) +
               "; " + " ".join(f"buf g{i} (y{i}, a);" for i in range(n)) + " endmodule")
        nl = parse_verilog(src)
        tr.insert_buffer_for_fanout(nl, "a", 8)
        worst = max(len(v) for v in nl.fanout_map().values())
        self.assertLessEqual(worst, 8)
        with self.assertRaises(ValueError):
            tr.insert_buffer_for_fanout(nl, "a", 1)

    def test_optimize_cone_depth(self):
        src = ("module m; input " + ", ".join(f"x{i}" for i in range(9)) +
               "; output y; wire " + ", ".join(f"n{i}" for i in range(7)) +
               "; and g0 (n0, x0, x1); " +
               " ".join(f"and g{i+1} (n{i+1}, n{i}, x{i+2});" for i in range(6)) +
               " and g7 (y, n6, x8); endmodule")
        nl = parse_verilog(src)
        self.assertEqual(ana.compute_logic_depth(nl, to_net="y")[0], 8)
        ok, _ = tr.optimize_cone_depth(nl, "y", 4)
        self.assertTrue(ok)
        self.assertEqual(ana.compute_logic_depth(nl, to_net="y")[0], 4)
        self.assertEqual(len(nl.gates), 8)  # old tree removed, not duplicated

    def test_inv_buf_pair(self):
        nl = load_sample()
        count, _ = tr.replace_inv_buf_pairs(nl)
        self.assertEqual(count, 1)
        self.assertEqual(nl.gates["g3"].output, "y")


class TestEndToEnd(unittest.TestCase):
    def test_heuristic_session_without_config(self):
        system = ContestSystem()  # heuristic-only, no API key
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            r = system.handle_request(
                "This is the beginning of testcase t1, record to t1.log")
            self.assertIn("t1", r)
            r = system.handle_request(f"Please read design from {os.path.abspath(SAMPLE)}")
            self.assertIn("successfully", r)
            self.assertIn("5 gate levels", system.handle_request(
                "What is the maximum logic depth to output y?"))
            self.assertIn("gc_buf1", system.handle_request(
                "Find buffers whose name includes gc"))
            r = system.handle_request(
                "Replace the found buffers with an AND gate and connect the other input to en")
            self.assertIn("Replaced 1", r)
            self.assertIn("g_dead", system.handle_request("Remove dangling gates"))

    def test_verify_condition_tool(self):
        d = ToolDispatcher()
        d.netlist = load_sample()
        out = d.dispatch({"tool": "verify_condition", "output": "y", "condition": "y=1"})
        self.assertNotIn("Error executing", out)

    def test_unknown_ff_message(self):
        d = ToolDispatcher()
        d.netlist = load_sample()
        out = d.dispatch({"tool": "same_clock", "ff1": "ff1", "ff2": "nope"})
        self.assertIn("not a flip-flop", out)


if __name__ == "__main__":
    unittest.main()
