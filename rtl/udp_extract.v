
module udp_extract (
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

    // ------------------------------------------------
    // Registers
    // ------------------------------------------------

    reg [15:0] count;

    // Skid buffer
    reg       skid_valid;
    reg [7:0] skid_data;
    reg       skid_last;

    // Header validation
    reg eth_ok;
    reg ip_ok;
    reg proto_ok;

    // Length extraction
    reg [7:0]  ip_len_hi;
    reg [15:0] ip_total_length;

    reg [7:0]  udp_len_hi;
    reg [15:0] udp_length;
    reg [15:0] payload_end;

    reg frame_ok;
    reg frag_ok ;

    // ------------------------------------------------
    // Handshake signals
    // ------------------------------------------------

    wire m_fire = m_axis_tvalid && m_axis_tready;

    // UDP payload starts at Ethernet byte 42
    wire keep = frame_ok &&
                (count >= 16'd42) &&
                (count <= payload_end);

    wire keep_last = s_axis_tlast ||
                     (count == payload_end);

    // Header and unwanted bytes can always be discarded.
    // Payload bytes require an available skid slot.
    assign s_axis_tready = !keep || !skid_valid;

    wire s_fire = s_axis_tvalid && s_axis_tready;

    wire [15:0] udp_length_in =
        {udp_len_hi, s_axis_tdata};

    // ------------------------------------------------
    // Input counter and packet parser
    // ------------------------------------------------

    always @(posedge aclk) begin
        if (!aresetn) begin
            count           <= 16'd0;

            eth_ok          <= 1'b0;
            ip_ok           <= 1'b0;
            proto_ok        <= 1'b0;

            ip_len_hi       <= 8'd0;
            ip_total_length <= 16'd0;

            udp_len_hi      <= 8'd0;
            udp_length      <= 16'd0;
            payload_end     <= 16'd0;

            frame_ok        <= 1'b0;
        end
        else if (s_fire) begin

            if (s_axis_tlast) begin
                count           <= 16'd0;

                eth_ok          <= 1'b0;
                ip_ok           <= 1'b0;
                proto_ok        <= 1'b0;

                ip_len_hi       <= 8'd0;
                ip_total_length <= 16'd0;

                udp_len_hi      <= 8'd0;
                udp_length      <= 16'd0;
                payload_end     <= 16'd0;

                frame_ok        <= 1'b0;
            end
            else begin

                count <= count + 1'b1;

                case (count)

                    // Ethernet EtherType: 0x0800
                    16'd12: eth_ok <= (s_axis_tdata == 8'h08);

                    16'd13: eth_ok <=
                        eth_ok && (s_axis_tdata == 8'h00);

                    // IPv4: version 4, IHL 5
                    16'd14: ip_ok <=
                        (s_axis_tdata == 8'h45);

                    // IPv4 total length: bytes 16,17
                    16'd16: ip_len_hi <= s_axis_tdata;

                    16'd17: ip_total_length <=
                        {ip_len_hi, s_axis_tdata};

                    16'd20: frag_ok <= (s_axis_tdata[5:0] == 6'd0);  
                    16'd21: frag_ok <= frag_ok && (s_axis_tdata == 8'd0);

                    // IPv4 protocol: UDP = 17
                    16'd23: proto_ok <=
                        (s_axis_tdata == 8'd17);

                    // UDP length: bytes 38,39
                    16'd38: udp_len_hi <= s_axis_tdata;

                    16'd39: begin
                        udp_length <= udp_length_in;

                        // UDP packet ends at byte 33 + UDP length
                        payload_end <=
                            16'd33 + udp_length_in;

                        // Validate packet lengths and headers
                        frame_ok <=
                            eth_ok &&
                            ip_ok &&
                            proto_ok &&
                            frag_ok && 
                            (udp_length_in >= 16'd8) &&
                            (ip_total_length >= 16'd20) &&
                            (udp_length_in <=
                                ip_total_length - 16'd20);
                    end

                endcase
            end
        end
    end

    // ------------------------------------------------
    // Output register + skid buffer
    // ------------------------------------------------

    always @(posedge aclk) begin
        if (!aresetn) begin
            m_axis_tvalid <= 1'b0;
            skid_valid    <= 1'b0;
        end
        else begin

            // Output register is available
            if (!m_axis_tvalid || m_axis_tready) begin

                if (skid_valid) begin

                    // Drain skid buffer
                    m_axis_tdata  <= skid_data;
                    m_axis_tlast  <= skid_last;
                    m_axis_tvalid <= 1'b1;

                    skid_valid <= 1'b0;

                end
                else if (s_fire && keep) begin

                    // Direct input-to-output transfer
                    m_axis_tdata  <= s_axis_tdata;
                    m_axis_tlast  <= keep_last;
                    m_axis_tvalid <= 1'b1;

                end
                else begin
                    m_axis_tvalid <= 1'b0;
                end
            end

            // Output stalled: store incoming payload
            else if (s_fire && keep) begin

                skid_data  <= s_axis_tdata;
                skid_last  <= keep_last;
                skid_valid <= 1'b1;

            end
        end
    end

endmodule
