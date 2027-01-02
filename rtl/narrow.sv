module narrow #( parameter int signed FRAC_I = 16, parameter int signed TOTAL_i = 32, TOTAL_f = 32, FRAC_F = 8) (input logic signed  [TOTAL_i-1:0] x, output logic signed  [TOTAL_f-1:0] y);


    localparam int diff = FRAC_I - FRAC_F;
    localparam int W = TOTAL_i + TOTAL_f + diff; 
    logic signed [W-1:0] mask, half, rem, shifted, rounded;
    logic round_up;
    localparam logic signed [W-1:0] max_val = (1 << (TOTAL_f - 1)) - 1;
    localparam logic signed [W-1:0] min_val = -(1 << (TOTAL_f - 1));

    always_comb begin
        {mask, half, rem, shifted, round_up} = '0;
        if (diff != 0) begin
            mask = (1 << diff) - 1;
            half = 1 << (diff - 1);
            rem  = x & mask;
            shifted  = x >>> diff;
            round_up = (rem > half) | ((rem == half) & ((shifted & 1) == 1));
            rounded  = shifted + round_up;
        end else begin
            rounded = x;
        end

if ((&rounded[W-1:TOTAL_f-1]) || !(|rounded[W-1:TOTAL_f-1]))
    y = rounded[TOTAL_f-1:0];
else
    y = rounded[W-1] ? min_val[TOTAL_f-1:0] : max_val[TOTAL_f-1:0];
    end
endmodule

