#ifndef INC_ACQUISITION_HPP_
#define INC_ACQUISITION_HPP_

#include "FreeRTOS.h"
#include "queue.h"
#include <cstdint>
#include <array>
#include "meas_config.hpp"

enum class SystemState : uint8_t
{
	OFF = 0,
	RUNNING_DSP,
	RUNNING_CALIBRATING
};

struct RawMeasBlock
{
	std::array<uint16_t, ADC_BUF_HALF_LENGTH> raw_x;
	std::array<uint16_t, ADC_BUF_HALF_LENGTH> raw_y;
};

struct XY
{
	float x;
	float y;
};

void init_acquisition(const MeasurementConfig& config);
void acquisition_start();
QueueHandle_t get_raw_queue();

#endif /* INC_ACQUISITION_HPP_ */
