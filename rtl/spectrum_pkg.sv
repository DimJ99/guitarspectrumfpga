package spectrum_pkg;

    localparam int SAMPLE_W   = 16;  localparam int SAMPLE_F   = 15;  // s Q1.15
    localparam int DEC_OUT_W  = 17;  localparam int DEC_OUT_F  = 15;  // s Q2.15
    localparam int DEC_COEF_W = 18;  localparam int DEC_COEF_F = 17;  // s Q1.17
    localparam int PFB_COEF_W = 18;  localparam int PFB_COEF_F = 15;  // s Q3.15
    localparam int PFB_OUT_W  = 18;  localparam int PFB_OUT_F  = 15;  // s Q3.15
    localparam int TWIDDLE_W  = 18;  localparam int TWIDDLE_F  = 16;  // s Q2.16
    localparam int FFT_OUT_W  = 24;  localparam int FFT_OUT_F  = 11;  // s Q13.11
    localparam int POWER_W    = 36;  localparam int POWER_F    = 11;  // u Q25.11
    localparam int SMOOTH_W   = 45;  localparam int SMOOTH_F   = 20;  // u Q25.20

    typedef logic signed [SAMPLE_W-1:0]   sample_t;
    typedef logic signed [DEC_OUT_W-1:0]  dec_out_t;
    typedef logic signed [DEC_COEF_W-1:0] dec_coef_t;
    typedef logic signed [PFB_COEF_W-1:0] pfb_coef_t;
    typedef logic signed [PFB_OUT_W-1:0]  pfb_out_t;
    typedef logic signed [TWIDDLE_W-1:0]  twiddle_t;
    typedef logic signed [FFT_OUT_W-1:0]  fft_out_t;

    typedef logic signed [POWER_W-1:0]  power_t;
    typedef logic signed [SMOOTH_W-1:0] smooth_t;

    typedef struct packed {
        twiddle_t re;
        twiddle_t im;
    } twiddle_cplx_t;

    typedef struct packed {
        fft_out_t re;
        fft_out_t im;
    } fft_cplx_t;

endpackage : spectrum_pkg
