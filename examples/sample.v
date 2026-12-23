// Sample gate-level netlist for cada0001_alpha.
// Try:  python3 cada0001_alpha.py < examples/requests.txt
module sample (clk, rst_n, a, b, c, en, y, z);
    input clk;
    input rst_n;
    input a;
    input b;
    input c;
    input en;
    output y;
    output z;
    wire n1;
    wire n2;
    wire gc_buf_out;
    wire inv_out;
    wire dangling_out;
    wire q1;
    and  g1 (n1, a, b);
    or   g2 (n2, n1, c);
    buf  gc_buf1 (gc_buf_out, n2);
    not  g3 (inv_out, gc_buf_out);
    buf  g4 (y, inv_out);
    and  g_dead (dangling_out, a, c);
    dff  ff1 (.clk(clk), .rst_n(rst_n), .d(n2), .q(q1));
    buf  g5 (z, q1);
endmodule
