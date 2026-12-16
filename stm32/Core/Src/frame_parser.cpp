#include "frame_parser.hpp"
#include <cstring>
#include <algorithm>
#include "main.h"
#include "frame.hpp"
#include "dispatcher.hpp"

frame::ParseStatus FrameParser::parse(const uint8_t* rx_data, size_t total_received_bytes, frame::ParsedFrame& out_frame)
{
	if (total_received_bytes < sizeof(frame::FrameHeader))
	{
		return frame::ParseStatus::INCOMPLETE;
	}

	std::memcpy(&out_frame.header, rx_data, sizeof(frame::FrameHeader));

	if (out_frame.header.sof != frame::FRAME_SOF)
	{
		return frame::ParseStatus::BAD_SOF;
	}

	if (out_frame.header.payload_len > frame::MAX_PAYLOAD_SIZE)
	{
		return frame::ParseStatus::PAYLOAD_TOO_BIG;
	}

	size_t expected_total_len = sizeof(frame::FrameHeader) + out_frame.header.payload_len + sizeof(uint16_t);
	if (total_received_bytes < expected_total_len)
	{
		return frame::ParseStatus::INCOMPLETE;
	}

	if (out_frame.header.payload_len > 0)
	{
		std::memcpy(out_frame.payload.data(), rx_data + sizeof(frame::FrameHeader), out_frame.header.payload_len);
	}

	std::memcpy(&out_frame.crc, rx_data + sizeof(frame::FrameHeader) + out_frame.header.payload_len, sizeof(uint16_t));

	uint16_t calculated_crc = compute_crc(rx_data, sizeof(frame::FrameHeader) + out_frame.header.payload_len);
	if (calculated_crc != out_frame.crc)
	{
		return frame::ParseStatus::CRC_MISMATCH;
	}

	return frame::ParseStatus::OK;
}

uint16_t FrameParser::compute_crc(const uint8_t* data, size_t len)
{
	uint16_t crc = 0xFFFF;
	for (size_t i = 0; i < len; ++i)
	{
		crc ^= data[i];
		for (uint8_t j = 0; j < 8; ++j)
		{
			if (crc & 1) crc = (crc >> 1) ^ 0xA001;
			else crc >>= 1;
		}
	}
	return crc;
}


void FrameParser::on_received()
{
	alignas(4) uint8_t linear_buf[sizeof(frame::FrameHeader) + frame::MAX_PAYLOAD_SIZE + sizeof(uint16_t)];

	while (usb_rx_buffer.available() >= sizeof(frame::FrameHeader))
	{
		size_t available_bytes = usb_rx_buffer.available();
		size_t bytes_to_copy = std::min(available_bytes, sizeof(linear_buf));

		usb_rx_buffer.peek(linear_buf, bytes_to_copy);

		if (linear_buf[0] != frame::FRAME_SOF)
		{
			uint8_t dummy;
			usb_rx_buffer.pop(dummy);
			continue;
		}

		frame::ParsedFrame frame{};
		frame::ParseStatus status = parse(linear_buf, bytes_to_copy, frame);

		if (status == frame::ParseStatus::OK)
		{
			size_t frame_total_bytes = sizeof(frame::FrameHeader) + frame.header.payload_len + sizeof(uint16_t);

			usb_rx_buffer.drop(frame_total_bytes);

			dispatch_frame(frame);

		}
		else if (status == frame::ParseStatus::INCOMPLETE)
		{
			break;
		}
		else
		{
			uint8_t dummy;
			usb_rx_buffer.pop(dummy);
		}
	}
}

size_t FrameParser::push_from_isr(const uint8_t* data, size_t len)
{
	return usb_rx_buffer.push_bulk(data, len);
}


