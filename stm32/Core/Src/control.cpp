#include "control.hpp"
#include "commands.hpp"
#include "dispatcher.hpp"
#include <span>
#include "config_util.hpp"
#include "stm32g474xx.h"
#include "meas_config.hpp"
#include <cstring>
#include "analog_front_end_config.hpp"
#include "dsp_task.hpp"
#include "calibration.hpp"
#include "external_sync.hpp"


MeasurementConfig current_config = MEASUREMENT_CONFIG_PWM_DEFAULT;
extern calibration cal;

extern uint8_t gen_mixer_sync_on;

static void init();

static void cmd_set_freq_mixer(std::span<const uint8_t> payload)
{
	if (payload.size() < sizeof(uint32_t))
	{
		return;
	}
	uint32_t freq_mhz;
	std::memcpy(&freq_mhz, payload.data(), sizeof(freq_mhz));
	if (freq_mhz < 500000 || freq_mhz > 1000000000)
	{
		return;
	}
	current_config.freq_mixer = float(freq_mhz) / 1000;
	if (gen_mixer_sync_on)
	{
		current_config.freq_output = current_config.freq_mixer;
	}
	setup_apply_config(current_config);

}

static void cmd_set_freq_gen(std::span<const uint8_t> payload)
{
	if (payload.size() < sizeof(uint32_t))
	{
		return;
	}
	uint32_t freq_mhz;
	std::memcpy(&freq_mhz, payload.data(), sizeof(freq_mhz));
	if (freq_mhz < 500000 || freq_mhz > 10000000000)
	{
		return;
	}
	current_config.freq_output = float(freq_mhz) / 1000;
	if (gen_mixer_sync_on)
	{
		current_config.freq_mixer = current_config.freq_output;
	}
	setup_apply_config(current_config);
}

static void cmd_set_excitation_gen(std::span<const uint8_t> payload)
{
	if (payload.size() < sizeof(uint8_t))
	{
		return;
	}
	MeasurementExcitation exct;
	std::memcpy(&exct, payload.data(), sizeof(exct));
	if (exct >= MeasurementExcitation::COUNT)
	{
		return;
	}
	current_config.excitation = exct;
	setup_apply_config(current_config);
}


static void cmd_set_gen_amp(std::span<const uint8_t> payload)
{
	if (payload.size() < sizeof(uint32_t))
	{
		return;
	}
	uint32_t amp;
	std::memcpy(&amp, payload.data(), sizeof(amp));
	if (amp > 3300)
	{
		return;
	}

	current_config.amp_output = float(amp)/1000.0f;
	setup_apply_config(current_config);
}


void control_task(void*)
{
	init();

}

static void cmd_set_input_mux(std::span<const uint8_t> payload)
{
	if (payload.size() < sizeof(uint8_t))
	{
		return;
	}

	uint8_t cmd;
	std::memcpy(&cmd, payload.data(), sizeof(cmd));

	AfeMuxConfig mux;
	auto cmd_l = cmd >> 4;
	switch (cmd_l)
	{
	case 0x08:
		mux = AfePresets::AFE_SRC_VIN;
		break;
	case 0x04:
		mux = AfePresets::AFE_SRC_VGEN;
		break;
	case 0x02:
		mux = AfePresets::AFE_SRC_GND;
		break;
	default:
		return;
	}
	mux.att = cmd & 0x01 ? AfePresets::AFE_ATT_ON : AfePresets::AFE_ATT_OFF;
	current_config.afe.cal_mux = mux;
	afe_set_input_source(mux);
}


static void cmd_set_coupling(std::span<const uint8_t> payload)
{
	if (payload.size() < sizeof(uint8_t))
	{
		return;
	}

	uint8_t state;
	std::memcpy(&state, payload.data(), sizeof(state));
	GPIO_PinState coupling = state ? AfePresets::AFE_COUPLING_DC : AfePresets::AFE_COUPLING_AC;
	current_config.afe.ac_dc_couple = coupling;
	afe_set_coupling(coupling);

}

static void cmd_set_afe_gain(std::span<const uint8_t> payload)
{
	if (payload.size() < sizeof(uint16_t))
	{
		return;
	}
	uint16_t gain;
	std::memcpy(&gain, payload.data(), sizeof(gain));

	PgaP1Config g1;
	PgaP2Config g2;

	switch(gain & 0x00ff)
	{
	case(0x0001):
		g1 = AfePresets::PGA_P1_GAIN_1X;
		break;
	case(0x0002):
		g1 = AfePresets::PGA_P1_GAIN_2X;
		break;
	case(0x0004):
		g1 = AfePresets::PGA_P1_GAIN_5X;
		break;
	case(0x0008):
		g1 = AfePresets::PGA_P1_GAIN_13X;
		break;
	default:
		return;
	}

	switch(gain & 0xff00)
	{
	case(0x0100):
		g2 = AfePresets::PGA_P2_GAIN_1X;
		break;
	case(0x0200):
		g2 = AfePresets::PGA_P2_GAIN_5X;
		break;
	case(0x0400):
		g2 = AfePresets::PGA_P2_GAIN_10X;
		break;
	default:
		return;
	}
	current_config.afe.p1 = g1;
	current_config.afe.p2 = g2;
	afe_set_p1_gain(g1);
	afe_set_p2_gain(g2);
}


static void cmd_set_ext_sync(std::span<const uint8_t> payload)
{
	constexpr size_t PAYLOAD_LEN = sizeof(uint8_t);
	if (payload.size() < PAYLOAD_LEN)
	{
		return;
	}
	uint8_t ext_sync_on;
	std::memcpy(&ext_sync_on, payload.data(), sizeof(uint8_t));

	if(ext_sync_on)
	{
		set_ext_sync_flag(1);
	}
	else
	{
		set_ext_sync_flag(0);
	}
}


static void cmd_calibrate(std::span<const uint8_t> payload)
{
	constexpr size_t PAYLOAD_LEN = sizeof(uint16_t) + sizeof(uint8_t) + 2 * sizeof(int32_t);   // 11
	if (payload.size() < PAYLOAD_LEN)
	{
		return;
	}

	uint16_t n_blocks;
	uint8_t  settle_blocks;
	int32_t  x_ref_mv, y_ref_mv;
	std::memcpy(&n_blocks, payload.data() + 0, sizeof(n_blocks));
	std::memcpy(&settle_blocks, payload.data() + 2, sizeof(settle_blocks));
	std::memcpy(&x_ref_mv, payload.data() + 3, sizeof(x_ref_mv));
	std::memcpy(&y_ref_mv, payload.data() + 7, sizeof(y_ref_mv));

	if (n_blocks == 0 || n_blocks > 64 || settle_blocks == 0)
	{
		return;
	}

	cal.start_calibration(n_blocks, x_ref_mv / 1000.0f, y_ref_mv / 1000.0f, settle_blocks);
}

static void cmd_sync_gen_mixer(std::span<const uint8_t> payload)
{
	constexpr size_t PAYLOAD_LEN = sizeof(uint8_t);
	if (payload.size() < PAYLOAD_LEN)
	{
		return;
	}
	uint8_t sync_on;
	std::memcpy(&sync_on, payload.data(), sizeof(uint8_t));
	gen_mixer_sync_on = sync_on;
	current_config.freq_mixer = current_config.freq_output;
	setup_apply_config(current_config);

}

static void init()
{
	dispatch_register_callback(CmdID::SET_FREQ_GEN, cmd_set_freq_gen);
	dispatch_register_callback(CmdID::SET_FREQ_MIXER, cmd_set_freq_mixer);
	dispatch_register_callback(CmdID::SET_EXCITATION_GEN, cmd_set_excitation_gen);
	dispatch_register_callback(CmdID::SET_EXCITATION_AMP, cmd_set_gen_amp);
	dispatch_register_callback(CmdID::SET_AFE_INPUT_MUX, cmd_set_input_mux);
	dispatch_register_callback(CmdID::SET_AFE_COUPLING, cmd_set_coupling);
	dispatch_register_callback(CmdID::SET_AFE_GAIN, cmd_set_afe_gain);
	dispatch_register_callback(CmdID::SET_EXT_SYNC, cmd_set_ext_sync);
	dispatch_register_callback(CmdID::CALIBRATE, cmd_calibrate);
	dispatch_register_callback(CmdID::SYNC_GEN_MIXER, cmd_sync_gen_mixer);
}
