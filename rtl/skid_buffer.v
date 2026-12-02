module skid_buffer (
    (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axis:m_axis, ASSOCIATED_RESET aresetn" *)
    input  wire       aclk,
    input  wire       aresetn,

    input  wire [7:0] s_axis_tdata,
    input  wire       s_axis_tvalid,
    output wire       s_axis_tready,
    input  wire       s_axis_tlast,

    output reg  [7:0] m_axis_tdata,
    output reg        m_axis_tvalid,
    input  wire       m_axis_tready,
    output reg        m_axis_tlast
);
    reg       skid_valid;
    reg [7:0] skid_data;
    reg       skid_last;

    assign s_axis_tready = ~skid_valid;                        // fix 1

    wire s_fire = s_axis_tready && s_axis_tvalid;
    wire m_fire = m_axis_tready && m_axis_tvalid;

    always @(posedge aclk) begin
        if (!aresetn) begin                                    // active-low
            m_axis_tvalid <= 1'b0;                             // only valids reset
            skid_valid    <= 1'b0;
        end
        else if (m_fire || !m_axis_tvalid) begin
            if (skid_valid) begin
                m_axis_tvalid <= 1'b1;
                m_axis_tdata  <= skid_data;
                m_axis_tlast  <= skid_last;
                skid_valid    <= 1'b0;
            end
            else if (s_fire) begin
                m_axis_tvalid <= 1'b1;
                m_axis_tdata  <= s_axis_tdata;
                m_axis_tlast  <= s_axis_tlast;
            end
            else
                m_axis_tvalid <= 1'b0;
        end
        else if (s_fire) begin
            skid_valid <= 1'b1;
            skid_data  <= s_axis_tdata;
            skid_last  <= s_axis_tlast;
        end
    end                                                        // fix 3
endmodule