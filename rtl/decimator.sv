import spectrum_pkg::*;
module decimator #(parameter int signed DOWNSAMPLE = 4, parameter int L = 129) (
    input logic clk, nrst, valid,
    input sample_t sample_in,
    output logic valido,
    output dec_out_t out_data
);

    logic [$clog2(L)-1:0] idx, next_idx;
    dec_coef_t stored1, stored1_q;
    ROM #(
        .TOTAL_DEPTH(L),
        .TOTAL_SIZE(DEC_COEF_W),
        .TYPE(1)
    ) rom (
        .clk(clk),
        .addr(idx),
        .data(stored1)
    );

    // ring buffer, power of 2 deep so the pointers wrap on their own
    localparam int ADDR_W = $clog2(L + DOWNSAMPLE);
    (* ram_style = "block" *) sample_t ram [0:(1 << ADDR_W)-1];
    sample_t stored0, stored0_q;
    logic [ADDR_W-1:0] wr_ptr, newest, rd_addr;
    logic [$clog2(L)-1:0] fill, fill_q; // older samples written since reset, stops at L-1

    always_ff @(posedge clk) begin : sample
        if (valid) ram[wr_ptr] <= sample_in;
        stored0 <= ram[rd_addr];
    end

    always_ff @(posedge clk or negedge nrst) begin : sample_ptr
        if (!nrst) begin
            wr_ptr <= '0;
            fill <= '0;
        end else if (valid) begin
            wr_ptr <= wr_ptr + 1'b1;
            if (fill < L - 1) fill <= fill + 1'b1;
        end
    end

    assign rd_addr = newest - ADDR_W'(idx);

    localparam int PROD_W = DEC_COEF_W + SAMPLE_W;
    localparam int ACC_W = PROD_W + $clog2(L);

    typedef enum logic [2:0] {
        S_IDLE,
        S_REGISTER,
        S_MULT,
        S_DONE
    } mac_state_t;

    mac_state_t state, next_state;
    logic signed [ACC_W-1:0] acc;
    logic acc_clear, out_en;

    dec_out_t temp;
    narrow #(
        .FRAC_I(SAMPLE_F + DEC_COEF_F),
        .TOTAL_i(ACC_W),
        .TOTAL_f(DEC_OUT_W),
        .FRAC_F(DEC_OUT_F)
    ) na (
        .x(acc),
        .y(temp)
    );

    logic [$clog2(DOWNSAMPLE)-1:0] count;
    always_ff @(posedge clk or negedge nrst) begin
        if (!nrst) count <= '0;
        else if (valid) count <= (count == DOWNSAMPLE - 1) ? '0 : count + 1'b1;
    end

    logic fire_sample;
    assign fire_sample = valid && (count == '0);

    logic signed [PROD_W-1:0] mult;
    logic read_valid_q, mult_valid_q, add_valid_q;

    always_comb begin : fsm_next_state
        next_state = state;
        case (state)
            S_IDLE: if (fire_sample) next_state = S_REGISTER;
            S_REGISTER: if (idx == L - 1) next_state = S_MULT;
            S_MULT: if (!read_valid_q && !mult_valid_q && !add_valid_q) next_state = S_DONE;
            S_DONE: next_state = S_IDLE;
            default: next_state = S_IDLE;
        endcase
    end

    always_comb begin : fsm_output
        acc_clear = 1'b0;
        out_en = 1'b0;
        next_idx = idx;

        case (state)
            S_IDLE: begin
                if (fire_sample) acc_clear = 1'b1;
            end

            S_REGISTER: begin
                if (idx < L - 1) next_idx = idx + 1'b1;
            end

            S_DONE: begin
                out_en = 1'b1;
            end

            default: ;
        endcase
    end

    // no reset here so these can pack into the DSP, the valid flags cover them
    always_ff @(posedge clk) begin : mac_data
        if (read_valid_q) begin
            stored0_q <= stored0;
            stored1_q <= stored1;
        end

        if (mult_valid_q) mult <= $signed(stored0_q) * $signed(stored1_q);

        if (acc_clear) acc <= '0;
        else if (add_valid_q) acc <= acc + mult;
    end

    always_ff @(posedge clk or negedge nrst) begin : fsm_state_reg
        if (!nrst) begin
            state <= S_IDLE;
            idx <= '0;
            newest <= '0;
            fill_q <= '0;
            out_data <= '0;
            valido <= 1'b0;
            read_valid_q <= 1'b0;
            mult_valid_q <= 1'b0;
            add_valid_q <= 1'b0;
        end else begin
            state <= next_state;

            if (acc_clear) begin
                idx <= '0;
                newest <= wr_ptr;
                fill_q <= fill;
                read_valid_q <= 1'b0;
                mult_valid_q <= 1'b0;
                add_valid_q <= 1'b0;
            end else begin
                idx <= next_idx;
                read_valid_q <= (state == S_REGISTER) && (idx <= fill_q);
                mult_valid_q <= read_valid_q;
                add_valid_q <= mult_valid_q;
            end

            if (out_en) begin
                out_data <= temp;
                valido <= 1'b1;
            end else begin
                valido <= 1'b0;
            end
        end
    end

endmodule
