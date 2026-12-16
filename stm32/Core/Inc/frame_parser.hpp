#ifndef INC_FRAME_PARSER_HPP_
#define INC_FRAME_PARSER_HPP_

#include "commands.hpp"
#include <cstdint>
#include <cstddef>
#include <array>
#include "ring_buffer.hpp"
#include "frame.hpp"



class FrameParser
{
public:

    static frame::ParseStatus parse(const uint8_t* rx_data, size_t total_received_bytes, frame::ParsedFrame& out_frame);
    void on_received();
    size_t push_from_isr(const uint8_t* data, size_t len);

private:
    RingBuffer<1024> usb_rx_buffer;
    static uint16_t compute_crc(const uint8_t* data, size_t len);
};



#endif /* INC_FRAME_PARSER_HPP_ */
