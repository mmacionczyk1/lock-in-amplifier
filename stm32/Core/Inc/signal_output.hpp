#ifndef INC_SIGNAL_OUTPUT_HPP_
#define INC_SIGNAL_OUTPUT_HPP_

#include "stm32g4xx_hal.h"
#include <cstdint>

constexpr std::size_t SINE_LUT_LENGTH = 64;
constexpr std::size_t SINE_LUT_RES_BITS = 12;

const uint32_t* signal_output_get_sine_lut();
void output_prepare_sine_lut(float amp);
HAL_StatusTypeDef signal_output_start_pwm(TIM_HandleTypeDef *htim);
HAL_StatusTypeDef signal_output_start_sine(DAC_HandleTypeDef *hdac, TIM_HandleTypeDef *trigger_timer);


#endif /* INC_SIGNAL_OUTPUT_HPP_ */
