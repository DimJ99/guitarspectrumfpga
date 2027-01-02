module ROM #(
    parameter int TOTAL_DEPTH = 2048,
    parameter int TOTAL_SIZE = 15,
    parameter int TYPE = 1
) (
    input logic clk,
    input logic [$clog2(TOTAL_DEPTH)-1:0] addr,
    output logic signed [TOTAL_SIZE-1:0] data
    
);
    (* rom_style = "block" *) logic signed [TOTAL_SIZE-1:0] mem [0:TOTAL_DEPTH-1];
    initial begin
        case (TYPE)
            1: $readmemh("dec.mem", mem);
            2: $readmemh("pfb.mem", mem);
            3: $readmemh("twiddle.mem", mem);
            4: $readmemh("log", mem);
        endcase
    end

    always_ff @(posedge clk) data <= mem[addr];
endmodule
