#include "analog_front_end_config.hpp"


const GainConfig GAIN_TABLE[GAIN_STAGES_COUNT] =
{
    { AfePresets::PGA_P1_GAIN_1X,  AfePresets::PGA_P2_GAIN_1X,  1.0f   },
    { AfePresets::PGA_P1_GAIN_2X,  AfePresets::PGA_P2_GAIN_1X,  2.0f   },
    { AfePresets::PGA_P1_GAIN_5X,  AfePresets::PGA_P2_GAIN_1X,  5.0f   },
    { AfePresets::PGA_P1_GAIN_13X, AfePresets::PGA_P2_GAIN_1X,  13.0f  },
    { AfePresets::PGA_P1_GAIN_5X,  AfePresets::PGA_P2_GAIN_10X, 50.0f  },
    { AfePresets::PGA_P1_GAIN_13X, AfePresets::PGA_P2_GAIN_10X, 130.0f }
};

static AfeMuxConfig current_input = AfePresets::AFE_SRC_VIN;

void afe_hardware_init(void)
{
    PgaConfig default_cfg = {
        .p1 = AfePresets::PGA_P1_GAIN_1X,
        .p2 = AfePresets::PGA_P2_GAIN_1X,
        .cal_mux = AfePresets::AFE_SRC_VIN,
        .ac_dc_couple = AfePresets::AFE_COUPLING_DC
    };

    afe_apply_config(default_cfg);
}

void afe_set_p1_gain(const PgaP1Config& cfg)
{
    HAL_GPIO_WritePin(P1_FB_PORT, P1_FB_PIN, cfg.fb);
    HAL_GPIO_WritePin(P1_G1_PORT, P1_G1_PIN, cfg.g1);
    HAL_GPIO_WritePin(P1_G2_PORT, P1_G2_PIN, cfg.g2);
    HAL_GPIO_WritePin(P1_G3_PORT, P1_G3_PIN, cfg.g3);
}

void afe_set_p2_gain(const PgaP2Config& cfg)
{
    HAL_GPIO_WritePin(P2_G1_PORT, P2_G1_PIN, cfg.g1);
    HAL_GPIO_WritePin(P2_G2_PORT, P2_G2_PIN, cfg.g2);
    HAL_GPIO_WritePin(P2_G3_PORT, P2_G3_PIN, cfg.g3);
}

void afe_set_input_source(const AfeMuxConfig& mux_cfg)
{
    HAL_GPIO_WritePin(CAL_VIN_PORT,  CAL_VIN_PIN,  mux_cfg.vin);
    HAL_GPIO_WritePin(CAL_VGEN_PORT, CAL_VGEN_PIN, mux_cfg.vgen);
    HAL_GPIO_WritePin(CAL_GND_PORT,  CAL_GND_PIN,  mux_cfg.gnd);
    HAL_GPIO_WritePin(CAL_ATT_PORT,  CAL_ATT_PIN,  mux_cfg.att);
    current_input = mux_cfg;
}

void afe_set_coupling(GPIO_PinState coupling)
{
    HAL_GPIO_WritePin(AC_DC_PORT, AC_DC_PIN, coupling);
}

void afe_apply_config(const PgaConfig& cfg)
{
    afe_set_p1_gain(cfg.p1);
    afe_set_p2_gain(cfg.p2);
    afe_set_input_source(cfg.cal_mux);
    HAL_GPIO_WritePin(AC_DC_PORT, AC_DC_PIN, cfg.ac_dc_couple);
}

AfeMuxConfig afe_get_input_source()
{
	return current_input;
}
