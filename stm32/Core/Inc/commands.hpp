#ifndef INC_COMMANDS_HPP_
#define INC_COMMANDS_HPP_

#include <cstdint>
#include <array>
#include <cstddef>

enum class CmdID : uint8_t
{
	PING = 0x00,
    SET_FREQ_MIXER,
    SET_FREQ_GEN,
    SET_EXCITATION_GEN,
	SET_EXCITATION_AMP,
    STOP_GEN,
	SET_AFE_GAIN,
	SET_AFE_COUPLING,
	SET_AFE_INPUT_MUX,
	CALIBRATE,
	SET_EXT_SYNC,
	SYNC_GEN_MIXER,
	LED_CONTROL
};


#endif /* INC_COMMANDS_HPP_ */
