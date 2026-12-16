#include "app_main.h"
#include "acquisition.hpp"
#include "stm32g4xx_hal.h"
#include "signal_output.hpp"
#include "meas_config.hpp"
#include "dsp_task.hpp"
#include "usb_bridge.h"
#include "control.hpp"
#include "external_sync.hpp"

extern HRTIM_HandleTypeDef hhrtim1;
extern TIM_HandleTypeDef htim3;
extern TIM_HandleTypeDef htim7;

void app_main(void)
{
	MeasurementConfig config = MEASUREMENT_CONFIG_PWM_DEFAULT;
	ref_capture_start();
	init_acquisition(config);
	usb_bridge_init();
	init_dsp_task();
	acquisition_start();
	control_task(nullptr);

}
