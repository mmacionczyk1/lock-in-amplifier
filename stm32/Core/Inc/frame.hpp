#ifndef INC_FRAME_HPP_
#define INC_FRAME_HPP_
#include <cstddef>
#include <cstdint>
#include "commands.hpp"

namespace frame
{
	static constexpr uint8_t FRAME_SOF = 0xAA;
	static constexpr size_t MAX_PAYLOAD_SIZE = 256;

	struct __attribute__((packed)) FrameHeader
	{
	    uint8_t sof;
	    CmdID cmd;
	    uint16_t payload_len;
	};

    enum class ParseStatus
	{
        OK,
		INCOMPLETE,
        BAD_SOF,
        PAYLOAD_TOO_BIG,
        CRC_MISMATCH
    };

    struct ParsedFrame
    {
        FrameHeader header;
        std::array<uint8_t, MAX_PAYLOAD_SIZE> payload;
        uint16_t crc;
    };
}



#endif /* INC_FRAME_HPP_ */
