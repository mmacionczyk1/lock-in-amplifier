#include "signal_output.hpp"
#include <array>
#include <cmath>
#include <numbers>
#include <algorithm>

static constexpr auto generate_base_sine_lut()
{
	std::array<uint16_t, SINE_LUT_LENGTH> base{};
	constexpr float PI = std::numbers::pi;
	constexpr float max_val = (1ULL << SINE_LUT_RES_BITS) - 1;
	constexpr float amp = max_val / 2.0;

	for (std::size_t i = 0; i < SINE_LUT_LENGTH; ++i)
	{
		float angle = (2.0 * PI * i) / SINE_LUT_LENGTH;
		base[i] = static_cast<uint16_t>((std::sin(angle) + 1.0) * amp + 0.5);
	}
	return base;
}



static constexpr auto base_lut_sine = generate_base_sine_lut();
static std::array<uint16_t, SINE_LUT_LENGTH> lut_sine{};

const uint32_t* signal_output_get_sine_lut()
{
    return reinterpret_cast<const uint32_t*>(lut_sine.data());
}

void output_prepare_sine_lut(float amp)
{
	amp = std::clamp(amp, 0.0f, 3.3f) / 3.3f;
	constexpr int32_t center = ((1 << SINE_LUT_RES_BITS) - 1) / 2;
	for (uint32_t i = 0; i < SINE_LUT_LENGTH; i++)
	{
		int32_t val = static_cast<int32_t>(base_lut_sine[i]) - center;
		lut_sine[i] = static_cast<uint16_t>((val * amp) + center);
	}
}


HAL_StatusTypeDef signal_output_start_pwm(TIM_HandleTypeDef *htim)
{
    HAL_StatusTypeDef status = HAL_TIM_Base_Start(htim);
    if (status != HAL_OK)
    {
        return status;
    }

    return HAL_TIM_PWM_Start(htim, TIM_CHANNEL_4);
}

HAL_StatusTypeDef signal_output_start_sine(DAC_HandleTypeDef *hdac, TIM_HandleTypeDef *trigger_timer)
{
    HAL_StatusTypeDef status = HAL_DAC_Start_DMA(hdac,
                                                 DAC_CHANNEL_2,
                                                 reinterpret_cast<const uint32_t*>(lut_sine.data()),
                                                 SINE_LUT_LENGTH,
                                                 DAC_ALIGN_12B_R);
    if (status != HAL_OK)
    {
        return status;
    }

    //return HAL_TIM_Base_Start_IT(trigger_timer);
    return HAL_TIM_Base_Start(trigger_timer);   // bez _IT
}
