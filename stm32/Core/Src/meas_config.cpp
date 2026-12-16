#include "meas_config.hpp"
#include "analog_front_end_config.hpp"

constexpr MeasurementConfig MEASUREMENT_CONFIG_PWM_DEFAULT = {
    .excitation = MeasurementExcitation::PWM,
    .afe = {
        .p1 = AfePresets::PGA_P1_GAIN_1X,
        .p2 = AfePresets::PGA_P2_GAIN_1X,
        .cal_mux = AfePresets::AFE_SRC_VIN,
        .ac_dc_couple = AfePresets::AFE_COUPLING_AC
    },
    .freq_mixer = 10000.0f,
    .freq_output = 10000.0f,
    .amp_output = 1.0f
};

constexpr MeasurementConfig MEASUREMENT_CONFIG_SINE_DEFAULT = {
    .excitation = MeasurementExcitation::SINE,
    .afe = {
        .p1 = AfePresets::PGA_P1_GAIN_1X,
        .p2 = AfePresets::PGA_P2_GAIN_1X,
        .cal_mux = AfePresets::AFE_SRC_VIN,
        .ac_dc_couple = AfePresets::AFE_COUPLING_AC
    },
    .freq_mixer = 1000.0f,
    .freq_output = 1000.0f,
    .amp_output = 1.0f
};

