#ifndef INC_MEAS_CONFIG_HPP_
#define INC_MEAS_CONFIG_HPP_

#include "analog_front_end_config.hpp"
#include <cstdint>
#include <cstddef>

inline constexpr std::size_t ADC_BUF_LENGTH = 1024U;
inline constexpr std::size_t ADC_BUF_HALF_LENGTH = ADC_BUF_LENGTH / 2U;
constexpr double   ADC_FS_MIN = 50e3;
constexpr uint32_t ADC_N_MIN  = 7;
inline constexpr uint32_t TIM7_CLOCK_F = 144'000'000UL;
inline constexpr float HRTIM_CLOCK_F = 144'000'000.0f;


enum class MeasurementExcitation : uint8_t
{
    PWM = 0,
    SINE,
	NO_EXCITATION,

	COUNT
};



struct MeasurementConfig
{
    MeasurementExcitation excitation{MeasurementExcitation::PWM};
    PgaConfig afe{};
    float freq_mixer{10'000.0f};
    float freq_output{10'000.0f};
    float amp_output{1.0f};
};

// ============================================================================

extern const MeasurementConfig MEASUREMENT_CONFIG_PWM_DEFAULT;
extern const MeasurementConfig MEASUREMENT_CONFIG_SINE_DEFAULT;


#endif /* INC_MEAS_CONFIG_HPP_ */
