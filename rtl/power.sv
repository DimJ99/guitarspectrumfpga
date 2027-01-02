import spectrum_pkg::*;
module power(
input logic clk,nrst,valid,
input fft_cplx_t x,
output power_t y,
output logic valido
);
logic signed [FFT_OUT_W* 2 - 1:0]re_sq_q, im_sq_q;
logic v1_q;
logic signed [FFT_OUT_W *2 :0] sum_sq_q;
logic v2_q;
power_t y_q;
    always_ff@(posedge clk)begin
        re_sq_q<=x.re*x.re;
        im_sq_q<=x.im*x.im;
        sum_sq_q<=re_sq_q+im_sq_q;
        y<=y_q;
        end
    always_ff@(posedge clk or negedge nrst)begin
    if(!nrst)begin
        v1_q<=1'b0;
        v2_q<=1'b0;
        valido<=1'b0;
    end else begin
        v1_q<=valid;
        v2_q<=v1_q;
        valido <=v2_q;
        end
    end


    narrow #(
        .FRAC_I (FFT_OUT_F * 2 ),
        .TOTAL_i(FFT_OUT_W * 2 + 1),
        .TOTAL_f(POWER_W ),
        .FRAC_F (POWER_F )
     ) a (
        .x(sum_sq_q),
        .y(y_q)
    );
endmodule
    