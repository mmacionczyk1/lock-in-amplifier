#include "acquisition.hpp"
#include "FreeRTOS.h"
#include "queue.h"
#include <cstdint>
#include "stm32g4xx_hal.h"
#include <algorithm>
#include "config_util.hpp"


extern ADC_HandleTypeDef hadc1;
extern ADC_HandleTypeDef hadc2;
extern TIM_HandleTypeDef htim7;


alignas(4) static std::array<uint16_t, ADC_BUF_LENGTH> adc_x;
alignas(4) static std::array<uint16_t, ADC_BUF_LENGTH> adc_y;

static QueueHandle_t raw_data_queue = nullptr;
static volatile uint32_t overruns = 0;

static void push_block(uint32_t offset)
{
	if (raw_data_queue == nullptr) return;

    RawMeasBlock b;
    std::copy_n(&adc_x[offset], ADC_BUF_HALF_LENGTH, b.raw_x.begin());
	std::copy_n(&adc_y[offset], ADC_BUF_HALF_LENGTH, b.raw_y.begin());

    BaseType_t woken = pdFALSE;
    if (xQueueSendFromISR(raw_data_queue, &b, &woken) != pdTRUE)
    {
    	overruns += 1;
    }
    portYIELD_FROM_ISR(woken);
}

extern "C"
{
	void HAL_ADC_ConvHalfCpltCallback(ADC_HandleTypeDef* h)
	{
		if (h->Instance == ADC1) push_block(0);
	}
}

extern "C"
{
	void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef* h)
	{
		if (h->Instance == ADC1) push_block(ADC_BUF_HALF_LENGTH);
	}
}

void init_acquisition(const MeasurementConfig& config)
{
	raw_data_queue = xQueueCreate(3, sizeof(RawMeasBlock));
	setup_apply_config(config);
	HAL_ADCEx_Calibration_Start(&hadc1, ADC_SINGLE_ENDED);
	HAL_ADCEx_Calibration_Start(&hadc2, ADC_SINGLE_ENDED);
}

void acquisition_start()
{
	start_output();
	HAL_TIM_Base_Start(&htim7);
	HAL_ADC_Start_DMA(&hadc1, reinterpret_cast<uint32_t*>(adc_x.data()), ADC_BUF_LENGTH);
	HAL_ADC_Start_DMA(&hadc2, reinterpret_cast<uint32_t*>(adc_y.data()), ADC_BUF_LENGTH);
}

QueueHandle_t get_raw_queue()
{
	return raw_data_queue;
}
