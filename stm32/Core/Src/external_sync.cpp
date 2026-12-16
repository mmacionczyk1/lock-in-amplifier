#include "external_sync.hpp"
#include "stm32g4xx_hal.h"
#include "meas_config.hpp"
#include "config_util.hpp"
#include "FreeRTOS.h"
#include "task.h"

#include <algorithm>
#include <cmath>


extern HRTIM_HandleTypeDef hhrtim1;
extern DMA_HandleTypeDef hdma_hrtim1_c;

extern const HRTIM_Prescaler_Entry hrtim_prescaler_table[8];

extern MeasurementConfig current_config;


static uint32_t ref_buf[REF_N];
static volatile uint8_t ext_sync_flag = 0;



void ext_sync_task(void* pvParameters)
{
	(void)pvParameters;
	while(1)
	{
		float fref = 0;
		if (ext_sync_flag && calc_fref(fref) &&
		    std::fabs(fref - current_config.freq_mixer) / current_config.freq_mixer > 0.005f)
		{
		    current_config.freq_mixer = fref;
		    setup_apply_config(current_config);
		}
		vTaskDelay(100);
	}

}

void set_ext_sync_flag(uint8_t flag)
{
	ext_sync_flag = flag;
}

void ref_capture_start(void)
{
	HAL_HRTIM_WaveformCountStart(&hhrtim1, HRTIM_TIMERID_TIMER_D);
    HAL_DMA_Start(hhrtim1.hdmaTimerD, (uint32_t)&HRTIM1->sTimerxRegs[HRTIM_TIMERINDEX_TIMER_D].CPT1xR, (uint32_t)ref_buf, REF_N);
    __HAL_HRTIM_TIMER_ENABLE_DMA(&hhrtim1, HRTIM_TIMERINDEX_TIMER_D, HRTIM_TIM_DMA_CPT1);
    xTaskCreate(ext_sync_task, "ExtSyncTask", 1024, nullptr, configMAX_PRIORITIES - 3, nullptr);
}


static uint32_t ref_snap[REF_N];

bool calc_fref(float& f_ref)
{
    uint32_t n = 0;
    for (uint32_t i = 0; i < REF_N; ++i) {
        uint32_t v = ref_buf[i] & 0xFFFF;
        if (v) ref_snap[n++] = v;
    }
    if (n < 48) return false;

    // mediana odporna na pojedyncze fałszywe zbocza
    std::nth_element(ref_snap, ref_snap + n / 2, ref_snap + n);
    const uint32_t med = ref_snap[n / 2];

    uint64_t sum = 0; uint32_t cnt = 0;
    for (uint32_t i = 0; i < n; ++i) {
        int32_t d = (int32_t)ref_snap[i] - (int32_t)med;
        if (std::abs(d) < (int32_t)(med / 20)) {   // ±5% od mediany
            sum += ref_snap[i]; ++cnt;
        }
    }
    if (cnt < (n * 3) / 4) return false;           // za dużo odrzuconych = brak locka

    f_ref = (HRTIM_CLOCK_F / 4.0f) / (float(sum) / cnt + 1.0f);
    return true;
}

