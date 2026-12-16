#ifndef INC_ANALOG_FRONT_END_CONFIG_HPP_
#define INC_ANALOG_FRONT_END_CONFIG_HPP_

#include "stm32g4xx_hal.h"
#include <cstdint>
#include <cstddef>
#include <array>

// ============================================================================

// PREAMP 1
#define P1_FB_PORT      GPIOB
#define P1_FB_PIN       GPIO_PIN_4  // Active HIGH

#define P1_G1_PORT      GPIOB
#define P1_G1_PIN       GPIO_PIN_6  // Active HIGH (~2x)

#define P1_G2_PORT      GPIOB
#define P1_G2_PIN       GPIO_PIN_7  // Active LOW  (~5x)

#define P1_G3_PORT      GPIOB
#define P1_G3_PIN       GPIO_PIN_5  // Active LOW  (~13x)

// PREAMP 2
#define P2_G1_PORT      GPIOA
#define P2_G1_PIN       GPIO_PIN_5  // Active HIGH (~-1x)

#define P2_G2_PORT      GPIOA
#define P2_G2_PIN       GPIO_PIN_7  // Active LOW  (~-5x)

#define P2_G3_PORT      GPIOA
#define P2_G3_PIN       GPIO_PIN_8  // Active LOW  (~-10x)

// CAL / MUX
#define CAL_VIN_PORT    GPIOA
#define CAL_VIN_PIN     GPIO_PIN_2  // Active HIGH

#define CAL_VGEN_PORT   GPIOA
#define CAL_VGEN_PIN    GPIO_PIN_3  // Active LOW

#define CAL_GND_PORT    GPIOA
#define CAL_GND_PIN     GPIO_PIN_4  // Active HIGH

#define CAL_ATT_PORT    GPIOB
#define CAL_ATT_PIN     GPIO_PIN_2  // Active LOW

// AC / DC
#define AC_DC_PORT      GPIOB
#define AC_DC_PIN       GPIO_PIN_9  // AC = LOW, DC = HIGH


// ============================================================================

struct PgaP1Config
{
    GPIO_PinState fb{GPIO_PIN_RESET};  // PB4
    GPIO_PinState g1{GPIO_PIN_RESET};  // PB6
    GPIO_PinState g2{GPIO_PIN_RESET};  // PB7
    GPIO_PinState g3{GPIO_PIN_RESET};  // PB5
};

struct PgaP2Config
{
    GPIO_PinState g1{GPIO_PIN_RESET};  // PA5
    GPIO_PinState g2{GPIO_PIN_RESET};  // PA7
    GPIO_PinState g3{GPIO_PIN_RESET};  // PA8
};

struct AfeMuxConfig
{
    GPIO_PinState vin{GPIO_PIN_RESET};   // PA2
    GPIO_PinState vgen{GPIO_PIN_RESET};  // PA3
    GPIO_PinState gnd{GPIO_PIN_RESET};   // PA4
    GPIO_PinState att{GPIO_PIN_RESET};   // PB2
};

struct PgaConfig
{
    PgaP1Config p1{};
    PgaP2Config p2{};
    AfeMuxConfig cal_mux{};
    GPIO_PinState ac_dc_couple{GPIO_PIN_RESET}; // PB9
};


// ============================================================================
namespace AfePresets
{
// PGA P1 Presets
inline constexpr PgaP1Config PGA_P1_GAIN_1X  { GPIO_PIN_SET,   GPIO_PIN_RESET, GPIO_PIN_SET,   GPIO_PIN_SET };
inline constexpr PgaP1Config PGA_P1_GAIN_2X  { GPIO_PIN_RESET, GPIO_PIN_SET,   GPIO_PIN_SET,   GPIO_PIN_SET };
inline constexpr PgaP1Config PGA_P1_GAIN_5X  { GPIO_PIN_RESET, GPIO_PIN_RESET, GPIO_PIN_RESET, GPIO_PIN_SET };
inline constexpr PgaP1Config PGA_P1_GAIN_13X { GPIO_PIN_RESET, GPIO_PIN_RESET, GPIO_PIN_SET,   GPIO_PIN_RESET };

// PGA P2 Presets
inline constexpr PgaP2Config PGA_P2_GAIN_1X  { GPIO_PIN_SET,   GPIO_PIN_SET,   GPIO_PIN_SET };
inline constexpr PgaP2Config PGA_P2_GAIN_5X  { GPIO_PIN_RESET, GPIO_PIN_RESET, GPIO_PIN_SET };
inline constexpr PgaP2Config PGA_P2_GAIN_10X { GPIO_PIN_RESET, GPIO_PIN_SET,   GPIO_PIN_RESET };

// MUX Presets
inline constexpr AfeMuxConfig AFE_SRC_VIN  { GPIO_PIN_SET,   GPIO_PIN_SET,   GPIO_PIN_RESET, GPIO_PIN_SET };
inline constexpr AfeMuxConfig AFE_SRC_VGEN { GPIO_PIN_RESET, GPIO_PIN_RESET, GPIO_PIN_RESET, GPIO_PIN_SET };
inline constexpr AfeMuxConfig AFE_SRC_GND  { GPIO_PIN_RESET, GPIO_PIN_SET,   GPIO_PIN_SET,   GPIO_PIN_SET };

// Att
inline constexpr GPIO_PinState AFE_ATT_ON  = GPIO_PIN_RESET;
inline constexpr GPIO_PinState AFE_ATT_OFF = GPIO_PIN_SET;

// AC/DC Coupling
inline constexpr GPIO_PinState AFE_COUPLING_DC = GPIO_PIN_SET;
inline constexpr GPIO_PinState AFE_COUPLING_AC = GPIO_PIN_RESET;

}


// ============================================================================

struct GainConfig
{
    PgaP1Config p1{};
    PgaP2Config p2{};
    float total_gain{1.0f};
};

const uint8_t GAIN_STAGES_COUNT = 6;
extern const GainConfig GAIN_TABLE[GAIN_STAGES_COUNT];


// ============================================================================

void afe_hardware_init();
void afe_apply_config(const PgaConfig& cfg);
void afe_set_p1_gain(const PgaP1Config& cfg);
void afe_set_p2_gain(const PgaP2Config& cfg);
void afe_set_input_source(const AfeMuxConfig& mux_cfg);
void afe_set_coupling(GPIO_PinState coupling);
AfeMuxConfig afe_get_input_source();

#endif /* INC_ANALOG_FRONT_END_CONFIG_HPP_ */
